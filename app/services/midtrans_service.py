"""Integrasi Midtrans Snap Sandbox API & verifikasi signature webhook SHA-512."""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Any
import httpx

from app.config import get_settings


def _basic_auth_header(server_key: str) -> str:
    encoded = base64.b64encode(f"{server_key}:".encode("utf-8")).decode("utf-8")
    return f"Basic {encoded}"


def create_snap_transaction(order: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    """Membuat transaksi Midtrans Snap Sandbox dan mengembalikan token + redirect_url."""
    settings = get_settings()
    if not settings.midtrans_server_key or settings.midtrans_server_key.startswith("SB-Mid-server-xxxx"):
        raise ValueError(
            "MIDTRANS_SERVER_KEY belum dikonfigurasi di file .env. "
            "Isi Server Key Sandbox Midtrans Anda terlebih dahulu."
        )

    payload = {
        "transaction_details": {
            "order_id": order["order_code"],
            "gross_amount": int(order["total_amount"]),
        },
        "item_details": [
            {
                "id": str(item["menu_id"]),
                "price": int(item["price"]),
                "quantity": int(item["quantity"]),
                "name": item["menu_name"][:50],
            }
            for item in items
        ],
        "customer_details": {
            "first_name": "Pelanggan Angsa",
            "notes": order.get("customer_note", "")[:100],
        },
    }

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": _basic_auth_header(settings.midtrans_server_key),
    }

    with httpx.Client(timeout=20.0) as client:
        resp = client.post(settings.midtrans_snap_url, json=payload, headers=headers)

    if resp.status_code >= 400:
        raise RuntimeError(f"Midtrans Snap error ({resp.status_code}): {resp.text}")

    data = resp.json()
    return {
        "token": data["token"],
        "redirect_url": data.get("redirect_url"),
    }


def verify_signature(
    order_id: str,
    status_code: str,
    gross_amount: str,
    signature_key: str,
    server_key: str | None = None,
) -> bool:
    """
    Verifikasi signature_key resmi Midtrans:
    SHA512(order_id + status_code + gross_amount + ServerKey)
    """
    key = server_key if server_key is not None else get_settings().midtrans_server_key
    if not key or not signature_key:
        return False

    raw = f"{order_id}{status_code}{gross_amount}{key}"
    expected = hashlib.sha512(raw.encode("utf-8")).hexdigest()
    return hmac.compare_digest(expected.lower(), signature_key.lower())


def fetch_transaction_status(order_code: str) -> dict[str, Any]:
    """Ambil status transaksi terbaru langsung dari API Midtrans v2."""
    settings = get_settings()
    if not settings.midtrans_server_key or settings.midtrans_server_key.startswith("SB-Mid-server-xxxx"):
        return {}

    url = f"{settings.midtrans_api_base_url}/{order_code}/status"
    headers = {
        "Accept": "application/json",
        "Authorization": _basic_auth_header(settings.midtrans_server_key),
    }
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(url, headers=headers)
        if resp.status_code >= 400:
            return {}
        return resp.json()
    except Exception:
        return {}
