"""Router API pelanggan, konsultasi AI, Midtrans Snap, dan Dashboard Angsa."""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import get_repo
from app.repository import FoodRepository, format_idr
from app.schemas import (
    CancelOrderResponse,
    ChatRequest,
    ChatResponse,
    ConfirmOrderResponse,
    DashboardOrdersResponse,
    OrderOut,
    OrderStatusResponse,
    SessionActionRequest,
    UpdateOrderStatusRequest,
)
from app.services.embedding_service import retrieve_candidate_menus, sync_missing_embeddings
from app.services.gemini_service import consult_menu_with_gemini
from app.services.midtrans_service import create_snap_transaction, fetch_transaction_status
from app.services.n8n_service import notify_n8n
from app.services.telegram_service import (
    send_paid_receipt_and_kitchen_alert,
    send_status_update_notification,
)

router = APIRouter(prefix="/api", tags=["api"])


def _build_detail_label(order: dict) -> str:
    items_summary = ", ".join(
        f"{item['menu_name']} x{item['quantity']}" for item in order.get("items", [])
    )
    return f"{order['order_code']} • {items_summary} • {format_idr(order['total_amount'])}"


@router.post("/chat", response_model=ChatResponse)
def chat_consultation(payload: ChatRequest, repo: FoodRepository = Depends(get_repo)):
    """Tahap 1: Konsultasi AI dengan Vector Search + Gemini + simpan draf order."""
    session_id = payload.session_id.strip()
    user_message = payload.message.strip()
    if not user_message:
        raise HTTPException(status_code=400, detail="Pesan tidak boleh kosong.")

    repo.save_chat_message(session_id, "user", user_message)
    history = repo.get_chat_history(session_id, limit=12)

    all_available = repo.get_available_menus()
    candidates = retrieve_candidate_menus(repo, user_message, top_k=10)

    reply_text, ai_summary, validated_items = consult_menu_with_gemini(
        user_message=user_message,
        chat_history=history,
        candidate_menus=candidates,
        all_available_menus=all_available,
    )

    draft_order = None
    if validated_items:
        draft_order = repo.upsert_draft_order(
            session_id=session_id,
            customer_note=user_message,
            ai_summary=ai_summary,
            validated_items=validated_items,
        )

    repo.save_chat_message(session_id, "assistant", reply_text)

    notify_n8n(
        "consultation_created",
        {
            "session_id": session_id,
            "user_message": user_message,
            "order_code": draft_order["order_code"] if draft_order else None,
            "total_amount": draft_order["total_amount"] if draft_order else 0,
        },
    )

    return ChatResponse(
        reply=reply_text,
        order=OrderOut(**draft_order) if draft_order else None,
        vector_matches_count=len(candidates),
    )


@router.get("/chat/history")
def get_chat_history(
    session_id: str = Query(..., min_length=3, max_length=64),
    repo: FoodRepository = Depends(get_repo),
):
    return {"messages": repo.get_chat_history(session_id, limit=60)}


@router.get("/orders/status", response_model=OrderStatusResponse)
def get_order_status(
    session_id: str = Query(..., min_length=3, max_length=64),
    repo: FoodRepository = Depends(get_repo),
):
    """Dipanggil otomatis setiap 5 detik oleh panel bawah UI Pelanggan."""
    order = repo.get_latest_active_order(session_id)
    if not order:
        return OrderStatusResponse(
            has_order=False,
            status_label="Belum ada pesanan",
            detail_label="Belum ada pesanan",
            order=None,
        )

    if order["status"] == "PENDING_PAYMENT" and order.get("snap_token"):
        tx = fetch_transaction_status(order["order_code"])
        tx_status = str(tx.get("transaction_status") or "").lower()
        fraud_status = str(tx.get("fraud_status") or "").lower()
        if tx_status == "settlement" or (tx_status == "capture" and fraud_status in ("", "accept")):
            paid_order, newly_paid = repo.apply_midtrans_settlement(
                order_code=order["order_code"],
                payment_type=tx.get("payment_type"),
                transaction_id=tx.get("transaction_id"),
            )
            if paid_order:
                if newly_paid:
                    send_paid_receipt_and_kitchen_alert(paid_order, paid_order["items"])
                    notify_n8n("midtrans_paid", paid_order)
                order = paid_order

    return OrderStatusResponse(
        has_order=True,
        status_label=order["status_label"],
        detail_label=_build_detail_label(order),
        order=OrderOut(**order),
    )


@router.post("/orders/cancel", response_model=CancelOrderResponse)
def cancel_order(payload: SessionActionRequest, repo: FoodRepository = Depends(get_repo)):
    """Tahap 2: Hapus draf pesanan dan kembalikan status ke 'Belum ada pesanan'."""
    cancelled = repo.cancel_draft_or_pending_order(payload.session_id.strip())
    msg = (
        "Draf pesanan berhasil dibatalkan. Status kembali ke Belum ada pesanan."
        if cancelled
        else "Belum ada draf pesanan aktif untuk dibatalkan."
    )
    repo.save_chat_message(payload.session_id.strip(), "assistant", msg)
    return CancelOrderResponse(message=msg)


@router.post("/orders/confirm", response_model=ConfirmOrderResponse)
def confirm_and_pay(payload: SessionActionRequest, repo: FoodRepository = Depends(get_repo)):
    """Tahap 2: Kunci order menjadi PENDING_PAYMENT dan buat Midtrans Snap Token."""
    try:
        order = repo.prepare_order_for_payment(payload.session_id.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if order.get("snap_token"):
        return ConfirmOrderResponse(
            message="Melanjutkan pembayaran Midtrans Snap untuk pesanan Anda.",
            order=OrderOut(**order),
            snap_token=order["snap_token"],
            snap_redirect_url=order.get("snap_redirect_url"),
        )

    try:
        snap_data = create_snap_transaction(order, order["items"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    updated_order = repo.save_snap_token(
        order_id=order["id"],
        snap_token=snap_data["token"],
        snap_redirect_url=snap_data.get("redirect_url"),
    )

    return ConfirmOrderResponse(
        message="Pesanan dikunci (PENDING_PAYMENT). Membuka pop-up pembayaran Midtrans Snap...",
        order=OrderOut(**updated_order),
        snap_token=snap_data["token"],
        snap_redirect_url=snap_data.get("redirect_url"),
    )


@router.post("/orders/{order_code}/sync-payment")
def sync_payment_status(order_code: str, repo: FoodRepository = Depends(get_repo)):
    """Sinkronisasi status transaksi langsung dari Midtrans API setelah Snap ditutup."""
    order = repo.get_order_by_code(order_code)
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")

    if order["status"] in ("PAID", "COOKING", "READY", "COMPLETED"):
        return {"order": OrderOut(**order), "synced": False}

    tx = fetch_transaction_status(order_code)
    tx_status = tx.get("transaction_status")
    fraud_status = tx.get("fraud_status")

    if tx_status == "settlement" or (tx_status == "capture" and fraud_status in (None, "accept")):
        paid_order, newly_paid = repo.apply_midtrans_settlement(
            order_code=order_code,
            payment_type=tx.get("payment_type"),
            transaction_id=tx.get("transaction_id"),
        )
        if paid_order and newly_paid:
            send_paid_receipt_and_kitchen_alert(paid_order, paid_order["items"])
            notify_n8n("midtrans_paid", paid_order)
        return {"order": OrderOut(**paid_order), "synced": newly_paid}

    if tx_status in ("expire", "cancel", "deny"):
        cancelled = repo.mark_order_cancelled_by_code(order_code)
        return {"order": OrderOut(**cancelled) if cancelled else None, "synced": True}

    return {"order": OrderOut(**order), "synced": False}


# --- Dashboard Angsa ---

@router.get("/dashboard/orders", response_model=DashboardOrdersResponse)
def get_dashboard_orders(
    status: Optional[str] = Query(default=None),
    repo: FoodRepository = Depends(get_repo),
):
    orders, counts = repo.list_dashboard_orders(status_filter=status)
    return DashboardOrdersResponse(
        orders=[OrderOut(**o) for o in orders],
        counts=counts,
    )


@router.patch("/orders/{order_id}/status", response_model=OrderOut)
def update_dashboard_order_status(
    order_id: int,
    payload: UpdateOrderStatusRequest,
    repo: FoodRepository = Depends(get_repo),
):
    """Tahap 4: Ubah status (PAID -> COOKING -> READY -> COMPLETED) & kirim Telegram."""
    try:
        updated_order = repo.advance_order_status(order_id, payload.status)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    send_status_update_notification(updated_order)
    notify_n8n("order_status_updated", updated_order)
    return OrderOut(**updated_order)


@router.post("/admin/embeddings/sync")
def trigger_embedding_sync(repo: FoodRepository = Depends(get_repo)):
    """Sinkronkan vector embedding untuk menu yang belum memiliki vector."""
    count = sync_missing_embeddings(repo)
    return {"synced": count}
