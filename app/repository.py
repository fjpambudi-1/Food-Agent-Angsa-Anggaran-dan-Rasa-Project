"""Repository layer untuk seluruh operasi PostgreSQL Food Agent Angsa."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid
from typing import Any, Optional
from psycopg_pool import ConnectionPool


STATUS_LABELS: dict[str, str] = {
    "DRAFT": "Draf Pesanan (Belum Dikonfirmasi)",
    "PENDING_PAYMENT": "Menunggu Pembayaran",
    "PAID": "Sudah Dibayar (Menunggu Dapur)",
    "COOKING": "Sedang Dimasak",
    "READY": "Siap Diambil / Disajikan",
    "COMPLETED": "Pesanan Selesai",
    "CANCELLED": "Dibatalkan",
}

ALLOWED_TRANSITIONS: dict[str, str] = {
    "PAID": "COOKING",
    "COOKING": "READY",
    "READY": "COMPLETED",
}

LIVE_STATUS_CHAT_NOTES: dict[str, str] = {
    "PAID": "💳 Pembayaran **LUNAS (PAID)**! Pesanan Anda telah masuk ke antrean Dapur Angsa.",
    "COOKING": "👨‍🍳 **Sedang Dimasak (COOKING)** — Dapur Angsa sedang menyiapkan hidangan Anda.",
    "READY": "🛎️ **Masakan Sudah Jadi & Siap Disajikan! (READY)** — Pesanan Anda sudah matang dan siap disajikan / diambil.",
    "COMPLETED": "✅ **Pesanan Selesai (COMPLETED)** — Hidangan telah selesai disajikan. Terima kasih telah memesan di Food Agent Angsa!",
}


def build_status_chat_message(order_code: str, status: str) -> Optional[str]:
    """Bangun teks gelembung chat status pesanan untuk disimpan ke chat_messages."""
    note = LIVE_STATUS_CHAT_NOTES.get(status)
    if not note or not order_code:
        return None
    return f"{note}\nKode Order: **{order_code}**"


def format_idr(amount: int) -> str:
    return f"Rp{amount:,}".replace(",", ".")


def generate_order_code() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    suffix = uuid.uuid4().hex[:6].upper()
    return f"ANGSA-{stamp}-{suffix}"


class FoodRepository:
    """Mengelola query menu, vector embedding, pesan chat, dan transaksi order."""

    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def _attach_items_to_orders(self, conn, orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not orders:
            return []
        order_ids = [o["id"] for o in orders]
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, order_id, menu_id, menu_name, price, quantity, subtotal
                FROM order_items
                WHERE order_id = ANY(%s)
                ORDER BY id ASC
                """,
                (order_ids,),
            )
            rows = cur.fetchall()

        items_by_order: dict[int, list[dict[str, Any]]] = {oid: [] for oid in order_ids}
        for r in rows:
            items_by_order.setdefault(r["order_id"], []).append(dict(r))

        enriched: list[dict[str, Any]] = []
        for order in orders:
            o = dict(order)
            o["status_label"] = STATUS_LABELS.get(o["status"], o["status"])
            o["items"] = items_by_order.get(o["id"], [])
            enriched.append(o)
        return enriched

    # --- Chat History ---

    def save_chat_message(self, session_id: str, role: str, content: str) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO chat_messages (session_id, role, content)
                    VALUES (%s, %s, %s)
                    """,
                    (session_id, role, content),
                )
            conn.commit()

    def get_chat_history(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT role, content, created_at
                    FROM chat_messages
                    WHERE session_id = %s
                    ORDER BY id DESC
                    LIMIT %s
                    """,
                    (session_id, limit),
                )
                rows = list(cur.fetchall())
        rows.reverse()
        return [dict(r) for r in rows]

    # --- Menus & Vector Search ---

    def get_available_menus(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, category, description, price, stock, spice_level, tags
                    FROM menus
                    WHERE stock > 0
                    ORDER BY category ASC, price ASC, id ASC
                    """
                )
                return [dict(r) for r in cur.fetchall()]

    def get_menus_missing_embedding(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, category, description, price, stock, spice_level, tags
                    FROM menus
                    WHERE embedding IS NULL
                    ORDER BY id ASC
                    """
                )
                return [dict(r) for r in cur.fetchall()]

    def update_menu_embedding(self, menu_id: int, embedding: list[float]) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE menus
                    SET embedding = %s::double precision[],
                        embedding_updated_at = NOW()
                    WHERE id = %s
                    """,
                    (embedding, menu_id),
                )
            conn.commit()

    def search_available_menus_by_vector(
        self, query_embedding: list[float], limit: int = 12
    ) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        id,
                        name,
                        category,
                        description,
                        price,
                        stock,
                        spice_level,
                        tags,
                        COALESCE(cosine_similarity(embedding, %s::double precision[]), 0.0) AS similarity
                    FROM menus
                    WHERE stock > 0
                    ORDER BY similarity DESC, price ASC, id ASC
                    LIMIT %s
                    """,
                    (query_embedding, limit),
                )
                return [dict(r) for r in cur.fetchall()]

    # --- Orders (Stage 1 - 4) ---

    def get_latest_active_order(self, session_id: str) -> Optional[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT *
                    FROM orders
                    WHERE session_id = %s
                      AND status IN ('DRAFT', 'PENDING_PAYMENT', 'PAID', 'COOKING', 'READY', 'COMPLETED')
                    ORDER BY updated_at DESC, id DESC
                    LIMIT 1
                    """,
                    (session_id,),
                )
                row = cur.fetchone()
            if not row:
                return None
            return self._attach_items_to_orders(conn, [dict(row)])[0]

    def get_order_by_code(self, order_code: str) -> Optional[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM orders WHERE order_code = %s", (order_code,))
                row = cur.fetchone()
            if not row:
                return None
            return self._attach_items_to_orders(conn, [dict(row)])[0]

    def get_order_by_id(self, order_id: int) -> Optional[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM orders WHERE id = %s", (order_id,))
                row = cur.fetchone()
            if not row:
                return None
            return self._attach_items_to_orders(conn, [dict(row)])[0]

    def upsert_draft_order(
        self,
        session_id: str,
        customer_note: str,
        ai_summary: str,
        validated_items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Buat atau perbarui order berstatus DRAFT milik session_id."""
        total_amount = sum(item["subtotal"] for item in validated_items)

        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, order_code
                    FROM orders
                    WHERE session_id = %s AND status = 'DRAFT'
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (session_id,),
                )
                existing = cur.fetchone()

                if existing:
                    order_id = existing["id"]
                    cur.execute(
                        """
                        UPDATE orders
                        SET customer_note = %s,
                            ai_summary = %s,
                            total_amount = %s,
                            updated_at = NOW()
                        WHERE id = %s
                        """,
                        (customer_note, ai_summary, total_amount, order_id),
                    )
                    cur.execute("DELETE FROM order_items WHERE order_id = %s", (order_id,))
                else:
                    order_code = generate_order_code()
                    cur.execute(
                        """
                        INSERT INTO orders (order_code, session_id, customer_note, ai_summary, status, total_amount)
                        VALUES (%s, %s, %s, %s, 'DRAFT', %s)
                        RETURNING id
                        """,
                        (order_code, session_id, customer_note, ai_summary, total_amount),
                    )
                    order_id = cur.fetchone()["id"]

                for item in validated_items:
                    cur.execute(
                        """
                        INSERT INTO order_items (order_id, menu_id, menu_name, price, quantity, subtotal)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            order_id,
                            item["menu_id"],
                            item["menu_name"],
                            item["price"],
                            item["quantity"],
                            item["subtotal"],
                        ),
                    )

                cur.execute("SELECT * FROM orders WHERE id = %s", (order_id,))
                order_row = dict(cur.fetchone())
            conn.commit()
            return self._attach_items_to_orders(conn, [order_row])[0]

    def cancel_draft_or_pending_order(self, session_id: str) -> bool:
        """Hapus order DRAFT (atau batalkan PENDING_PAYMENT) milik session_id."""
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, status
                    FROM orders
                    WHERE session_id = %s AND status IN ('DRAFT', 'PENDING_PAYMENT')
                    ORDER BY updated_at DESC, id DESC
                    LIMIT 1
                    """,
                    (session_id,),
                )
                row = cur.fetchone()
                if not row:
                    return False

                if row["status"] == "DRAFT":
                    cur.execute("DELETE FROM orders WHERE id = %s", (row["id"],))
                else:
                    cur.execute(
                        """
                        UPDATE orders
                        SET status = 'CANCELLED', updated_at = NOW()
                        WHERE id = %s
                        """,
                        (row["id"],),
                    )
            conn.commit()
            return True

    def prepare_order_for_payment(self, session_id: str) -> dict[str, Any]:
        """Kunci order DRAFT menjadi PENDING_PAYMENT setelah validasi stok."""
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT *
                    FROM orders
                    WHERE session_id = %s AND status IN ('DRAFT', 'PENDING_PAYMENT')
                    ORDER BY updated_at DESC, id DESC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    (session_id,),
                )
                order_row = cur.fetchone()
                if not order_row:
                    raise ValueError("Belum ada draf pesanan untuk dikonfirmasi. Silakan chat terlebih dahulu.")

                order_id = order_row["id"]
                cur.execute(
                    """
                    SELECT oi.menu_id, oi.menu_name, oi.quantity, m.price, m.stock
                    FROM order_items oi
                    JOIN menus m ON m.id = oi.menu_id
                    WHERE oi.order_id = %s
                    """,
                    (order_id,),
                )
                items = cur.fetchall()
                if not items:
                    raise ValueError("Keranjang draf pesanan masih kosong.")

                total_amount = 0
                for item in items:
                    if item["stock"] < item["quantity"]:
                        raise ValueError(
                            f"Stok '{item['menu_name']}' tersisa {item['stock']}, tidak cukup untuk {item['quantity']} porsi."
                        )
                    subtotal = item["price"] * item["quantity"]
                    total_amount += subtotal
                    cur.execute(
                        """
                        UPDATE order_items
                        SET price = %s, subtotal = %s
                        WHERE order_id = %s AND menu_id = %s
                        """,
                        (item["price"], subtotal, order_id, item["menu_id"]),
                    )

                # Jika sudah punya snap_token di PENDING_PAYMENT dengan total yang sama, kembalikan
                new_order_code = (
                    order_row["order_code"]
                    if order_row["status"] == "PENDING_PAYMENT" and order_row["snap_token"]
                    else generate_order_code()
                )
                cur.execute(
                    """
                    UPDATE orders
                    SET status = 'PENDING_PAYMENT',
                        order_code = %s,
                        total_amount = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (new_order_code, total_amount, order_id),
                )
                updated_order = dict(cur.fetchone())
            conn.commit()
            return self._attach_items_to_orders(conn, [updated_order])[0]

    def save_snap_token(
        self, order_id: int, snap_token: str, snap_redirect_url: Optional[str]
    ) -> dict[str, Any]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE orders
                    SET snap_token = %s,
                        snap_redirect_url = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (snap_token, snap_redirect_url, order_id),
                )
                updated = dict(cur.fetchone())
            conn.commit()
            return self._attach_items_to_orders(conn, [updated])[0]

    def apply_midtrans_settlement(
        self,
        order_code: str,
        payment_type: Optional[str] = None,
        transaction_id: Optional[str] = None,
    ) -> tuple[Optional[dict[str, Any]], bool]:
        """
        Ubah order menjadi PAID & kurangi stok secara idempotent.
        Mengembalikan (order, newly_paid_flag).
        """
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM orders WHERE order_code = %s FOR UPDATE",
                    (order_code,),
                )
                order_row = cur.fetchone()
                if not order_row:
                    return None, False

                if order_row["status"] in ("PAID", "COOKING", "READY", "COMPLETED"):
                    attached = self._attach_items_to_orders(conn, [dict(order_row)])[0]
                    return attached, False

                cur.execute(
                    "SELECT menu_id, quantity FROM order_items WHERE order_id = %s",
                    (order_row["id"],),
                )
                items = cur.fetchall()
                for item in items:
                    cur.execute(
                        """
                        UPDATE menus
                        SET stock = GREATEST(stock - %s, 0)
                        WHERE id = %s
                        """,
                        (item["quantity"], item["menu_id"]),
                    )

                cur.execute(
                    """
                    UPDATE orders
                    SET status = 'PAID',
                        payment_type = COALESCE(%s, payment_type),
                        midtrans_transaction_id = COALESCE(%s, midtrans_transaction_id),
                        paid_at = COALESCE(paid_at, NOW()),
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (payment_type, transaction_id, order_row["id"]),
                )
                updated = dict(cur.fetchone())

                paid_chat_msg = build_status_chat_message(updated["order_code"], "PAID")
                if paid_chat_msg:
                    cur.execute(
                        """
                        INSERT INTO chat_messages (session_id, role, content)
                        VALUES (%s, 'assistant', %s)
                        """,
                        (updated["session_id"], paid_chat_msg),
                    )
            conn.commit()
            return self._attach_items_to_orders(conn, [updated])[0], True

    def mark_order_cancelled_by_code(self, order_code: str) -> Optional[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE orders
                    SET status = 'CANCELLED', updated_at = NOW()
                    WHERE order_code = %s AND status IN ('DRAFT', 'PENDING_PAYMENT')
                    RETURNING *
                    """,
                    (order_code,),
                )
                row = cur.fetchone()
            conn.commit()
            if not row:
                return None
            return self._attach_items_to_orders(conn, [dict(row)])[0]

    # --- Dashboard Angsa ---

    def list_dashboard_orders(self, status_filter: Optional[str] = None) -> tuple[list[dict[str, Any]], dict[str, int]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                if status_filter and status_filter in ("PAID", "COOKING", "READY", "COMPLETED", "PENDING_PAYMENT"):
                    cur.execute(
                        """
                        SELECT *
                        FROM orders
                        WHERE status = %s
                        ORDER BY updated_at DESC, id DESC
                        LIMIT 100
                        """,
                        (status_filter,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT *
                        FROM orders
                        WHERE status IN ('PAID', 'COOKING', 'READY', 'COMPLETED', 'PENDING_PAYMENT')
                        ORDER BY
                            CASE status
                                WHEN 'PAID' THEN 1
                                WHEN 'COOKING' THEN 2
                                WHEN 'READY' THEN 3
                                WHEN 'PENDING_PAYMENT' THEN 4
                                WHEN 'COMPLETED' THEN 5
                                ELSE 6
                            END ASC,
                            updated_at DESC,
                            id DESC
                        LIMIT 100
                        """
                    )
                rows = [dict(r) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT status, COUNT(*)::int AS cnt
                    FROM orders
                    WHERE status IN ('PAID', 'COOKING', 'READY', 'COMPLETED', 'PENDING_PAYMENT')
                    GROUP BY status
                    """
                )
                counts = {"PENDING_PAYMENT": 0, "PAID": 0, "COOKING": 0, "READY": 0, "COMPLETED": 0}
                for c in cur.fetchall():
                    counts[c["status"]] = c["cnt"]

            enriched = self._attach_items_to_orders(conn, rows)
        return enriched, counts

    def advance_order_status(self, order_id: int, target_status: str) -> dict[str, Any]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,))
                row = cur.fetchone()
                if not row:
                    raise LookupError("Pesanan tidak ditemukan.")

                expected_next = ALLOWED_TRANSITIONS.get(row["status"])
                if expected_next != target_status:
                    raise ValueError(
                        f"Transisi status tidak valid: {row['status']} -> {target_status}. "
                        f"Status berikutnya yang diizinkan: {expected_next or 'tidak ada'}."
                    )

                cur.execute(
                    """
                    UPDATE orders
                    SET status = %s, updated_at = NOW()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (target_status, order_id),
                )
                updated = dict(cur.fetchone())

                status_chat_msg = build_status_chat_message(updated["order_code"], target_status)
                if status_chat_msg:
                    cur.execute(
                        """
                        INSERT INTO chat_messages (session_id, role, content)
                        VALUES (%s, 'assistant', %s)
                        """,
                        (updated["session_id"], status_chat_msg),
                    )
            conn.commit()
            return self._attach_items_to_orders(conn, [updated])[0]
