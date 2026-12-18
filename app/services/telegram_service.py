"""Layanan notifikasi struk & progres dapur via Telegram Bot API sendMessage."""

from __future__ import annotations

import html
import logging
from typing import Any
import httpx

from app.config import get_settings
from app.repository import format_idr

logger = logging.getLogger(__name__)


def send_telegram_message(html_text: str) -> bool:
    """Kirim pesan HTML ke Telegram menggunakan Bot API sendMessage."""
    settings = get_settings()
    if (
        not settings.telegram_bot_token
        or not settings.telegram_chat_id
        or settings.telegram_bot_token.startswith("1234567890:")
    ):
        logger.info("Telegram belum dikonfigurasi; pesan dilewati.")
        return False

    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    payload = {
        "chat_id": settings.telegram_chat_id,
        "text": html_text,
        "parse_mode": "HTML",
    }

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(url, json=payload)
        if resp.status_code >= 400:
            logger.warning("Telegram sendMessage gagal (%s): %s", resp.status_code, resp.text)
            return False
        return True
    except Exception as exc:
        logger.warning("Error mengirim pesan Telegram: %s", exc)
        return False


def send_paid_receipt_and_kitchen_alert(order: dict[str, Any], items: list[dict[str, Any]]) -> bool:
    """Kirim struk pembayaran lunas & peringatan pesanan baru ke Dapur Angsa."""
    item_lines = "\n".join(
        f"• {html.escape(it['menu_name'])} x{it['quantity']} — {format_idr(it['subtotal'])}"
        for it in items
    )
    payment_method = html.escape(order.get("payment_type") or "Midtrans Snap")
    note = html.escape(order.get("customer_note") or "-")

    text = (
        "🧾 <b>STRUK PEMBAYARAN &amp; PERINGATAN DAPUR ANGSA</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 Kode Order: <code>{html.escape(order['order_code'])}</code>\n"
        "💳 Status: <b>LUNAS (PAID)</b>\n"
        f"🏦 Metode: {payment_method}\n\n"
        "<b>Rincian Pesanan:</b>\n"
        f"{item_lines}\n\n"
        f"💰 <b>Total Bayar: {format_idr(order['total_amount'])}</b>\n"
        f"📝 Catatan: {note}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🔥 <i>Mohon Dapur Angsa segera memproses pesanan melalui Dashboard Angsa!</i>"
    )
    return send_telegram_message(text)


def send_status_update_notification(order: dict[str, Any]) -> bool:
    """Kirim update progres dapur lengkap ke Telegram saat status berubah di Dashboard Angsa."""
    status_templates = {
        "COOKING": (
            "👨‍🍳 <b>UPDATE PESANAN ANGSA — SEDANG DIMASAK (COOKING)</b>",
            "✅ PAID ➔ 🔥 <b>COOKING</b> ➔ ⬜ READY ➔ ⬜ COMPLETED",
            "Dapur Angsa sedang memasak pesanan Anda. Mohon ditunggu sebentar ya!",
        ),
        "READY": (
            "🛎️ <b>MASAKAN SUDAH JADI &amp; SIAP DISAJIKAN! (READY)</b>",
            "✅ PAID ➔ ✅ COOKING ➔ 🔔 <b>READY</b> ➔ ⬜ COMPLETED",
            "🍽️ <b>Masakan pesanan Anda sudah matang dan siap disajikan / diambil di Dapur Angsa!</b>",
        ),
        "COMPLETED": (
            "✅ <b>PESANAN SELESAI DISAJIKAN (COMPLETED)</b>",
            "✅ PAID ➔ ✅ COOKING ➔ ✅ READY ➔ 🎉 <b>COMPLETED</b>",
            "🙏 <i>Pesanan telah selesai disajikan. Selamat menikmati hidangan Dapur Angsa &amp; terima kasih!</i>",
        ),
    }
    tpl = status_templates.get(order["status"])
    if not tpl:
        return False

    title, progress_bar, detail_msg = tpl
    items = order.get("items") or []
    item_lines = (
        "\n".join(
            f"• {html.escape(it['menu_name'])} x{it['quantity']}"
            for it in items
        )
        if items
        else "-"
    )

    text = (
        f"{title}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 Kode: <code>{html.escape(order['order_code'])}</code>\n"
        f"📊 Progres: {progress_bar}\n\n"
        f"{detail_msg}\n\n"
        "<b>Daftar Menu:</b>\n"
        f"{item_lines}\n\n"
        f"💰 Total: <b>{format_idr(order['total_amount'])}</b>"
    )
    return send_telegram_message(text)
