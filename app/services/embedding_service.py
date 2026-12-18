"""Layanan Vector & Embedding menu menggunakan Google GenAI (gemini-embedding-001)."""

from __future__ import annotations

import logging
from typing import Any, Optional
from google import genai
from google.genai import types

from app.config import get_settings

logger = logging.getLogger(__name__)


def _has_valid_gemini_key(api_key: str) -> bool:
    return bool(api_key and api_key != "your_gemini_api_key_here")


def build_menu_embedding_text(menu: dict[str, Any]) -> str:
    """Bangun teks deskriptif kaya konteks untuk menghasilkan vector menu."""
    spice = menu.get("spice_level", 0)
    spice_desc = (
        "tidak pedas"
        if spice == 0
        else ("sedikit pedas" if spice <= 2 else ("pedas" if spice <= 4 else "sangat pedas mercon"))
    )
    return (
        f"Nama: {menu['name']}. "
        f"Kategori: {menu['category']}. "
        f"Harga: Rp{menu['price']}. "
        f"Level Pedas: {spice}/5 ({spice_desc}). "
        f"Deskripsi: {menu['description']} "
        f"Kata Kunci: {menu.get('tags', '')}"
    )


def embed_text(text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> Optional[list[float]]:
    """Hasilkan vector embedding 768-dimensi via google-genai."""
    settings = get_settings()
    if not _has_valid_gemini_key(settings.gemini_api_key):
        return None

    try:
        client = genai.Client(api_key=settings.gemini_api_key)
        response = client.models.embed_content(
            model=settings.gemini_embedding_model,
            contents=text,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=settings.gemini_embedding_dim,
            ),
        )
        if response.embeddings and response.embeddings[0].values:
            return list(response.embeddings[0].values)
    except Exception as exc:
        logger.warning("Gagal menghasilkan embedding Gemini: %s", exc)
    return None


def sync_missing_embeddings(repo) -> int:
    """Isi kolom embedding pada tabel menus yang masih NULL."""
    missing = repo.get_menus_missing_embedding()
    if not missing:
        return 0

    synced = 0
    for menu in missing:
        vec = embed_text(build_menu_embedding_text(menu), task_type="RETRIEVAL_DOCUMENT")
        if vec:
            repo.update_menu_embedding(menu["id"], vec)
            synced += 1
    return synced


def retrieve_candidate_menus(repo, user_query: str, top_k: int = 10) -> list[dict[str, Any]]:
    """
    Hybrid Vector Search:
    1. Ambil menu berstok > 0 paling mirip secara semantik dengan query pelanggan.
    2. Pastikan minimal 3 MINUMAN dan 3 MAKANAN termurah berstok > 0 ikut masuk
       kandidat agar kombinasi paket makan + minum sesuai anggaran selalu tersedia.
    """
    all_available = repo.get_available_menus()
    if not all_available:
        return []

    query_vec = embed_text(user_query, task_type="RETRIEVAL_QUERY")
    if not query_vec:
        return all_available

    vector_matches = repo.search_available_menus_by_vector(query_vec, limit=top_k)
    seen_ids = {m["id"] for m in vector_matches}
    merged = list(vector_matches)

    for cat in ("MAKANAN", "MINUMAN"):
        cat_items = sorted(
            [m for m in all_available if m["category"] == cat],
            key=lambda x: x["price"],
        )[:3]
        for item in cat_items:
            if item["id"] not in seen_ids:
                item_copy = dict(item)
                item_copy["similarity"] = item_copy.get("similarity", 0.0)
                merged.append(item_copy)
                seen_ids.add(item["id"])

    return merged


if __name__ == "__main__":
    from app.database import close_pool, init_pool
    from app.repository import FoodRepository

    logging.basicConfig(level=logging.INFO)
    pool = init_pool()
    try:
        repo = FoodRepository(pool)
        count = sync_missing_embeddings(repo)
        print(f"Selesai sinkronisasi embedding untuk {count} menu.")
    finally:
        close_pool()
