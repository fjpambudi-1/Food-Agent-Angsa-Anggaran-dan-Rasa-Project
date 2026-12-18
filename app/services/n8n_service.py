"""Helper opsional untuk meneruskan event bisnis ke workflow n8n."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import json
import logging
from typing import Any
from uuid import UUID
import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


def _json_default(value: Any) -> Any:
    """Konversi tipe non-JSON bawaan Python (mis. datetime PostgreSQL) agar aman diserialisasi."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (set, tuple)):
        return list(value)
    return str(value)


def sanitize_for_json(payload: Any) -> Any:
    """Hasilkan struktur dict/list murni yang dijamin JSON-serializable."""
    return json.loads(json.dumps(payload, default=_json_default))


def notify_n8n(event_type: str, payload: dict[str, Any]) -> bool:
    """Kirim event JSON ke N8N_WEBHOOK_URL bila dikonfigurasi (non-fatal)."""
    url = get_settings().n8n_webhook_url
    if not url:
        return False

    try:
        safe_body = sanitize_for_json({"event": event_type, "data": payload})
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(url, json=safe_body)
        if resp.status_code >= 400:
            logger.warning(
                "n8n webhook '%s' mengembalikan HTTP %s: %s",
                event_type,
                resp.status_code,
                resp.text[:200],
            )
            return False
        return True
    except Exception as exc:
        logger.warning("Gagal meneruskan event '%s' ke n8n: %s", event_type, exc)
        return False
