"""Webhook endpoint resmi Midtrans Snap Notification."""

from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import get_repo
from app.repository import FoodRepository
from app.services.midtrans_service import verify_signature
from app.services.n8n_service import notify_n8n
from app.services.telegram_service import send_paid_receipt_and_kitchen_alert

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@router.post("/midtrans")
def midtrans_webhook(payload: dict[str, Any], repo: FoodRepository = Depends(get_repo)):
    """
    Tahap 3:
    1. Verifikasi signature_key Midtrans (SHA-512).
    2. Jika settlement/capture valid, ubah order ke PAID & kurangi stok secara idempotent.
    3. Kirim struk & peringatan dapur ke Telegram via Bot API sendMessage.
    """
    order_id = str(payload.get("order_id", ""))
    status_code = str(payload.get("status_code", ""))
    gross_amount = str(payload.get("gross_amount", ""))
    signature_key = str(payload.get("signature_key", ""))

    if not verify_signature(order_id, status_code, gross_amount, signature_key):
        raise HTTPException(status_code=403, detail="Invalid Midtrans signature_key")

    tx_status = str(payload.get("transaction_status", "")).lower()
    fraud_status = str(payload.get("fraud_status", "")).lower()
    payment_type = payload.get("payment_type")
    transaction_id = payload.get("transaction_id")

    if tx_status == "settlement" or (tx_status == "capture" and fraud_status in ("", "accept")):
        paid_order, newly_paid = repo.apply_midtrans_settlement(
            order_code=order_id,
            payment_type=payment_type,
            transaction_id=transaction_id,
        )
        if not paid_order:
            raise HTTPException(status_code=404, detail="Order tidak ditemukan.")

        telegram_sent = False
        if newly_paid:
            telegram_sent = send_paid_receipt_and_kitchen_alert(paid_order, paid_order["items"])
            notify_n8n("midtrans_paid", paid_order)

        return {
            "status": "ok",
            "order_code": paid_order["order_code"],
            "order_status": paid_order["status"],
            "newly_paid": newly_paid,
            "telegram_sent": telegram_sent,
        }

    if tx_status in ("expire", "cancel", "deny"):
        cancelled = repo.mark_order_cancelled_by_code(order_id)
        return {
            "status": "ok",
            "order_code": order_id,
            "order_status": cancelled["status"] if cancelled else "UNCHANGED",
        }

    return {
        "status": "ok",
        "order_code": order_id,
        "transaction_status": tx_status,
    }
