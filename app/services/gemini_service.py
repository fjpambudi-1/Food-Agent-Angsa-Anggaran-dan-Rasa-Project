"""Layanan konsultasi menu & penyusunan paket menggunakan Gemini API (google-genai)."""

from __future__ import annotations

import logging
import re
from typing import Any
from google import genai
from google.genai import types

from app.config import get_settings
from app.repository import format_idr
from app.schemas import GeminiConsultationSchema

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = """Kamu adalah Asisten AI Food Agent Angsa yang ramah, cerdas, dan teliti dalam Bahasa Indonesia.
Tugasmu membantu pelanggan memilih paket makanan, camilan, dan/atau minuman dari Dapur Angsa sesuai anggaran dan selera mereka.

Aturan Ketat:
1. HANYA pilih menu dari daftar "MENU TERSEDIA (STOK > 0)" yang diberikan. Jangan pernah mengarang nama menu, harga, atau menu_id di luar daftar tersebut.
2. Perhatikan anggaran pelanggan! Jika pelanggan menyebut angka uang (mis. Rp30.000), usahakan total harga semua item <= anggaran tersebut.
3. Jika pelanggan meminta kombinasi (mis. "makanan pedas plus minum"), wajib sertakan makanan sesuai selera DAN minuman yang cocok agar total tetap masuk bujet.
4. Pada field `reply_message`, jelaskan rekomendasi paket secara ringkas, sertakan rincian harga per item dan total harga, lalu ajak pelanggan menekan tombol "✅ Konfirmasi & Bayar" jika setuju atau "Batalkan" untuk membatalkan.
5. Jika anggaran terlalu kecil untuk menu termurah, beri tahu dengan sopan dan sarankan pilihan terdekat tanpa memaksa item melebihi anggaran kecuali tidak ada pilihan lain.
"""


def _extract_budget_idr(text: str) -> int | None:
    """Ekstrak angka anggaran sederhana dari teks (mis. 'Rp30.000', '30rb', '30k')."""
    lowered = text.lower().replace(".", "").replace(",", "")
    rb_match = re.search(r"(\d+)\s*(?:rb|ribu|k)\b", lowered)
    if rb_match:
        return int(rb_match.group(1)) * 1000
    rp_match = re.search(r"(?:rp\s*)?(\d{4,7})\b", lowered)
    if rp_match:
        return int(rp_match.group(1))
    return None


def _validate_and_price_items(
    raw_items: list[dict[str, int]],
    available_by_id: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Validasi ulang menu_id, stok, dan hitung harga asli dari PostgreSQL."""
    merged_qty: dict[int, int] = {}
    for item in raw_items:
        mid = int(item["menu_id"])
        qty = int(item["quantity"])
        if mid in available_by_id and qty > 0:
            merged_qty[mid] = merged_qty.get(mid, 0) + qty

    validated: list[dict[str, Any]] = []
    for mid, qty in merged_qty.items():
        menu = available_by_id[mid]
        if menu["stock"] <= 0:
            continue
        safe_qty = min(qty, menu["stock"])
        subtotal = menu["price"] * safe_qty
        validated.append(
            {
                "menu_id": menu["id"],
                "menu_name": menu["name"],
                "price": menu["price"],
                "quantity": safe_qty,
                "subtotal": subtotal,
            }
        )
    return validated


def _deterministic_fallback_recommend(
    user_message: str,
    candidates: list[dict[str, Any]],
) -> tuple[str, str, list[dict[str, Any]]]:
    """Fallback cerdas berbasis vector score & anggaran jika Gemini API tidak tersedia."""
    budget = _extract_budget_idr(user_message) or 35000
    lowered = user_message.lower()
    wants_spicy = any(k in lowered for k in ("pedas", "mercon", "geprek", "seblak", "sambal"))
    wants_drink = any(k in lowered for k in ("minum", "es", "teh", "jeruk", "kopi", "plus"))

    foods = [m for m in candidates if m["category"] == "MAKANAN" and m["stock"] > 0]
    drinks = [m for m in candidates if m["category"] == "MINUMAN" and m["stock"] > 0]

    if wants_spicy:
        foods.sort(key=lambda m: (-m["spice_level"], -float(m.get("similarity", 0.0)), m["price"]))
    else:
        foods.sort(key=lambda m: (-float(m.get("similarity", 0.0)), m["price"]))

    drinks.sort(key=lambda m: (-float(m.get("similarity", 0.0)), m["price"]))

    chosen: list[dict[str, Any]] = []
    remaining = budget

    if wants_drink and drinks:
        cheapest_drink = min(drinks, key=lambda d: d["price"])
        matching_foods = [f for f in foods if f["price"] + cheapest_drink["price"] <= budget]
        if matching_foods:
            main_food = matching_foods[0]
            chosen.append(main_food)
            remaining -= main_food["price"]
            best_drink = next((d for d in drinks if d["price"] <= remaining), cheapest_drink)
            chosen.append(best_drink)
        elif foods:
            chosen.append(min(foods, key=lambda f: f["price"]))
    elif foods:
        affordable = [f for f in foods if f["price"] <= budget]
        chosen.append(affordable[0] if affordable else min(foods, key=lambda f: f["price"]))

    if not chosen and candidates:
        chosen.append(min(candidates, key=lambda m: m["price"]))

    validated = [
        {
            "menu_id": m["id"],
            "menu_name": m["name"],
            "price": m["price"],
            "quantity": 1,
            "subtotal": m["price"],
        }
        for m in chosen
    ]
    total = sum(i["subtotal"] for i in validated)
    lines = [f"- {i['menu_name']} (1x) — {format_idr(i['subtotal'])}" for i in validated]
    reply = (
        "Berikut rekomendasi paket dari **Food Agent Angsa** untuk Anda:\n"
        + "\n".join(lines)
        + f"\n\n**Total: {format_idr(total)}**\n"
        + "Jika sudah cocok, klik tombol **✅ Konfirmasi & Bayar** untuk melanjutkan ke pembayaran Midtrans, atau **Batalkan** untuk menghapus draf."
    )
    summary = ", ".join(f"{i['menu_name']} x{i['quantity']}" for i in validated)
    return reply, summary, validated


def consult_menu_with_gemini(
    user_message: str,
    chat_history: list[dict[str, Any]],
    candidate_menus: list[dict[str, Any]],
    all_available_menus: list[dict[str, Any]],
) -> tuple[str, str, list[dict[str, Any]]]:
    """Kirim kandidat menu berstok > 0 ke Gemini API dan validasi rekomendasi."""
    if not all_available_menus:
        return (
            "Maaf, seluruh stok menu Dapur Angsa sedang habis saat ini.",
            "",
            [],
        )

    available_by_id = {m["id"]: m for m in all_available_menus}
    settings = get_settings()

    if not settings.gemini_api_key or settings.gemini_api_key == "your_gemini_api_key_here":
        return _deterministic_fallback_recommend(user_message, candidate_menus)

    menu_lines = []
    for m in candidate_menus:
        sim_score = m.get("similarity")
        sim_txt = f" | Skor Kemiripan Vector: {sim_score:.3f}" if sim_score is not None else ""
        menu_lines.append(
            f"- menu_id={m['id']} | {m['name']} | Kategori={m['category']} | "
            f"Harga={format_idr(m['price'])} ({m['price']}) | Stok={m['stock']} | "
            f"Pedas={m['spice_level']}/5 | {m['description']}{sim_txt}"
        )

    history_lines = []
    for msg in chat_history[-6:]:
        speaker = "Pelanggan" if msg["role"] == "user" else "Food Agent Angsa"
        history_lines.append(f"{speaker}: {msg['content']}")

    prompt = (
        "RIWAYAT CHAT TERAKHIR:\n"
        + ("\n".join(history_lines) if history_lines else "(Percakapan baru)")
        + "\n\nMENU TERSEDIA (STOK > 0):\n"
        + "\n".join(menu_lines)
        + f"\n\nPERMINTAAN PELANGGAN SAAT INI:\n{user_message}"
    )

    try:
        client = genai.Client(api_key=settings.gemini_api_key)
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiConsultationSchema,
                temperature=0.3,
            ),
        )
        parsed = GeminiConsultationSchema.model_validate_json(response.text)
        raw_items = [{"menu_id": it.menu_id, "quantity": it.quantity} for it in parsed.items]
        validated_items = _validate_and_price_items(raw_items, available_by_id)

        if not validated_items and parsed.items:
            return _deterministic_fallback_recommend(user_message, candidate_menus)

        return parsed.reply_message, parsed.ai_summary, validated_items
    except Exception as exc:
        logger.warning("Fallback konsultasi karena error Gemini API: %s", exc)
        return _deterministic_fallback_recommend(user_message, candidate_menus)
