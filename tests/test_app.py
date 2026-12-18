"""Automated verification tests for Food Agent Angsa."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Optional

from fastapi.testclient import TestClient
import pytest

from app.dependencies import get_repo
from app.main import app
from app.repository import (
    ALLOWED_TRANSITIONS,
    STATUS_LABELS,
    build_status_chat_message,
    generate_order_code,
)
from app.services.n8n_service import notify_n8n

ROOT_DIR = Path(__file__).resolve().parent.parent


def _cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class InMemoryFoodRepository:
    """Mock repository in-memory yang meniru kontrak FoodRepository PostgreSQL."""

    def __init__(self):
        self.menus: list[dict[str, Any]] = [
            {
                "id": 1,
                "name": "Ayam Geprek Sambal Bawang + Nasi",
                "category": "MAKANAN",
                "description": "Ayam geprek pedas sambal bawang",
                "price": 18000,
                "stock": 10,
                "spice_level": 4,
                "tags": "pedas ayam nasi",
                "embedding": [0.9, 0.2, 0.1],
            },
            {
                "id": 2,
                "name": "Bakso Urat Kuah Pedas",
                "category": "MAKANAN",
                "description": "Bakso pedas stok habis",
                "price": 18000,
                "stock": 0,
                "spice_level": 4,
                "tags": "pedas bakso",
                "embedding": [0.95, 0.1, 0.1],
            },
            {
                "id": 3,
                "name": "Es Teh Manis Jumbo",
                "category": "MINUMAN",
                "description": "Es teh manis dingin segar",
                "price": 5000,
                "stock": 20,
                "spice_level": 0,
                "tags": "minuman dingin manis",
                "embedding": [0.2, 0.9, 0.1],
            },
            {
                "id": 4,
                "name": "Nasi Ayam Bakar Madu",
                "category": "MAKANAN",
                "description": "Ayam bakar madu manis gurih",
                "price": 23000,
                "stock": 8,
                "spice_level": 1,
                "tags": "tidak pedas manis",
                "embedding": [0.1, 0.2, 0.9],
            },
        ]
        self.orders: list[dict[str, Any]] = []
        self.chat_messages: list[dict[str, Any]] = []
        self._next_order_id = 1

    def save_chat_message(self, session_id: str, role: str, content: str) -> None:
        self.chat_messages.append(
            {
                "session_id": session_id,
                "role": role,
                "content": content,
                "created_at": datetime.now(timezone.utc),
            }
        )

    def get_chat_history(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        msgs = [m for m in self.chat_messages if m["session_id"] == session_id]
        return msgs[-limit:]

    def get_available_menus(self) -> list[dict[str, Any]]:
        return [dict(m) for m in self.menus if m["stock"] > 0]

    def get_menus_missing_embedding(self) -> list[dict[str, Any]]:
        return [dict(m) for m in self.menus if m.get("embedding") is None]

    def update_menu_embedding(self, menu_id: int, embedding: list[float]) -> None:
        for m in self.menus:
            if m["id"] == menu_id:
                m["embedding"] = embedding

    def search_available_menus_by_vector(
        self, query_embedding: list[float], limit: int = 12
    ) -> list[dict[str, Any]]:
        scored = []
        for m in self.menus:
            if m["stock"] > 0:
                copy = dict(m)
                copy["similarity"] = _cosine_sim(m["embedding"], query_embedding)
                scored.append(copy)
        scored.sort(key=lambda x: (-x["similarity"], x["price"]))
        return scored[:limit]

    def _enrich(self, order: dict[str, Any]) -> dict[str, Any]:
        copy = dict(order)
        copy["status_label"] = STATUS_LABELS[copy["status"]]
        return copy

    def get_latest_active_order(self, session_id: str) -> Optional[dict[str, Any]]:
        active = [
            o
            for o in self.orders
            if o["session_id"] == session_id
            and o["status"] in ("DRAFT", "PENDING_PAYMENT", "PAID", "COOKING", "READY", "COMPLETED")
        ]
        if not active:
            return None
        return self._enrich(active[-1])

    def get_order_by_code(self, order_code: str) -> Optional[dict[str, Any]]:
        for o in self.orders:
            if o["order_code"] == order_code:
                return self._enrich(o)
        return None

    def get_order_by_id(self, order_id: int) -> Optional[dict[str, Any]]:
        for o in self.orders:
            if o["id"] == order_id:
                return self._enrich(o)
        return None

    def upsert_draft_order(
        self,
        session_id: str,
        customer_note: str,
        ai_summary: str,
        validated_items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        total_amount = sum(i["subtotal"] for i in validated_items)
        now = datetime.now(timezone.utc)
        for o in self.orders:
            if o["session_id"] == session_id and o["status"] == "DRAFT":
                o["customer_note"] = customer_note
                o["ai_summary"] = ai_summary
                o["total_amount"] = total_amount
                o["items"] = [dict(i) for i in validated_items]
                o["updated_at"] = now
                return self._enrich(o)

        new_order = {
            "id": self._next_order_id,
            "order_code": generate_order_code(),
            "session_id": session_id,
            "customer_note": customer_note,
            "ai_summary": ai_summary,
            "status": "DRAFT",
            "total_amount": total_amount,
            "snap_token": None,
            "snap_redirect_url": None,
            "payment_type": None,
            "midtrans_transaction_id": None,
            "paid_at": None,
            "created_at": now,
            "updated_at": now,
            "items": [dict(i) for i in validated_items],
        }
        self._next_order_id += 1
        self.orders.append(new_order)
        return self._enrich(new_order)

    def cancel_draft_or_pending_order(self, session_id: str) -> bool:
        for idx in range(len(self.orders) - 1, -1, -1):
            o = self.orders[idx]
            if o["session_id"] == session_id and o["status"] in ("DRAFT", "PENDING_PAYMENT"):
                if o["status"] == "DRAFT":
                    self.orders.pop(idx)
                else:
                    o["status"] = "CANCELLED"
                    o["updated_at"] = datetime.now(timezone.utc)
                return True
        return False

    def prepare_order_for_payment(self, session_id: str) -> dict[str, Any]:
        for o in reversed(self.orders):
            if o["session_id"] == session_id and o["status"] in ("DRAFT", "PENDING_PAYMENT"):
                menu_map = {m["id"]: m for m in self.menus}
                for item in o["items"]:
                    m = menu_map[item["menu_id"]]
                    if m["stock"] < item["quantity"]:
                        raise ValueError(f"Stok {m['name']} tidak cukup.")
                o["status"] = "PENDING_PAYMENT"
                o["updated_at"] = datetime.now(timezone.utc)
                return self._enrich(o)
        raise ValueError("Belum ada draf pesanan untuk dikonfirmasi.")

    def save_snap_token(
        self, order_id: int, snap_token: str, snap_redirect_url: Optional[str]
    ) -> dict[str, Any]:
        for o in self.orders:
            if o["id"] == order_id:
                o["snap_token"] = snap_token
                o["snap_redirect_url"] = snap_redirect_url
                o["updated_at"] = datetime.now(timezone.utc)
                return self._enrich(o)
        raise LookupError("Order not found")

    def apply_midtrans_settlement(
        self,
        order_code: str,
        payment_type: Optional[str] = None,
        transaction_id: Optional[str] = None,
    ) -> tuple[Optional[dict[str, Any]], bool]:
        for o in self.orders:
            if o["order_code"] == order_code:
                if o["status"] in ("PAID", "COOKING", "READY", "COMPLETED"):
                    return self._enrich(o), False
                menu_map = {m["id"]: m for m in self.menus}
                for item in o["items"]:
                    menu_map[item["menu_id"]]["stock"] = max(
                        menu_map[item["menu_id"]]["stock"] - item["quantity"], 0
                    )
                o["status"] = "PAID"
                o["payment_type"] = payment_type
                o["midtrans_transaction_id"] = transaction_id
                o["paid_at"] = datetime.now(timezone.utc)
                o["updated_at"] = datetime.now(timezone.utc)
                paid_msg = build_status_chat_message(o["order_code"], "PAID")
                if paid_msg:
                    self.save_chat_message(o["session_id"], "assistant", paid_msg)
                return self._enrich(o), True
        return None, False

    def mark_order_cancelled_by_code(self, order_code: str) -> Optional[dict[str, Any]]:
        for o in self.orders:
            if o["order_code"] == order_code:
                o["status"] = "CANCELLED"
                o["updated_at"] = datetime.now(timezone.utc)
                return self._enrich(o)
        return None

    def list_dashboard_orders(self, status_filter: Optional[str] = None):
        relevant = [
            self._enrich(o)
            for o in self.orders
            if o["status"] in ("PAID", "COOKING", "READY", "COMPLETED", "PENDING_PAYMENT")
        ]
        counts = {"PENDING_PAYMENT": 0, "PAID": 0, "COOKING": 0, "READY": 0, "COMPLETED": 0}
        for o in relevant:
            counts[o["status"]] += 1
        if status_filter:
            relevant = [o for o in relevant if o["status"] == status_filter]
        return relevant, counts

    def advance_order_status(self, order_id: int, target_status: str) -> dict[str, Any]:
        for o in self.orders:
            if o["id"] == order_id:
                expected = ALLOWED_TRANSITIONS.get(o["status"])
                if expected != target_status:
                    raise ValueError(f"Transisi tidak valid: {o['status']} -> {target_status}")
                o["status"] = target_status
                o["updated_at"] = datetime.now(timezone.utc)
                status_msg = build_status_chat_message(o["order_code"], target_status)
                if status_msg:
                    self.save_chat_message(o["session_id"], "assistant", status_msg)
                return self._enrich(o)
        raise LookupError("Pesanan tidak ditemukan.")


@pytest.fixture()
def test_client():
    repo = InMemoryFoodRepository()
    app.dependency_overrides[get_repo] = lambda: repo
    with TestClient(app) as client:
        yield client, repo
    app.dependency_overrides.clear()


def test_ui_customer_and_dashboard_branding(test_client):
    client, _ = test_client
    res = client.get("/")
    assert res.status_code == 200
    html = res.text

    assert "Food Agent Angsa" in html
    assert "Chat simulasi — Gemini + PostgreSQL + Midtrans + Telegram" in html
    assert "Saya punya Rp30.000, ingin makanan pedas plus minum..." in html
    assert "Kirim" in html
    assert "Konfirmasi &amp; Bayar" in html
    assert "Batalkan" in html
    assert "Cek status" in html
    assert "Status pesanan" in html
    assert "Belum ada pesanan" in html
    assert "Pembaruan otomatis setiap 5 detik" in html
    assert "umkm" not in html.lower()
    # Pastikan hanya ada 3 tombol aksi cepat di row quick-actions
    assert html.count('class="btn-purple" type="button"') == 3
    assert "/static/js/chat.js?v=2" in html

    js_res = client.get("/static/js/chat.js")
    assert js_res.status_code == 200
    assert "createFreshSessionId" in js_res.text
    assert "localStorage.removeItem(SESSION_KEY)" in js_res.text
    assert "localStorage.getItem(SESSION_KEY)" not in js_res.text

    dash_res = client.get("/dashboard")
    assert dash_res.status_code == 200
    assert "Dashboard Angsa" in dash_res.text
    assert "(sinkron tiap 5 detik)" in dash_res.text
    assert "umkm" not in dash_res.text.lower()


def test_end_to_end_stages_1_to_4(test_client, monkeypatch):
    client, repo = test_client
    telegram_messages: list[str] = []

    monkeypatch.setattr(
        "app.services.embedding_service.embed_text",
        lambda _text, task_type="RETRIEVAL_QUERY": [0.9, 0.2, 0.1],
    )
    monkeypatch.setattr(
        "app.routers.api.create_snap_transaction",
        lambda order, _items: {
            "token": f"snap-tok-{order['order_code']}",
            "redirect_url": f"https://app.sandbox.midtrans.com/snap/v2/vtweb/{order['order_code']}",
        },
    )
    monkeypatch.setattr(
        "app.services.telegram_service.send_telegram_message",
        lambda txt: telegram_messages.append(txt) or True,
    )
    monkeypatch.setenv("MIDTRANS_SERVER_KEY", "SB-Mid-server-TESTKEY")
    from app.config import get_settings
    get_settings.cache_clear()

    session_id = "test-session-angsa-1"

    # Tahap 1: Konsultasi & Vector Search (pastikan stok=0 tidak pernah terpilih)
    chat_res = client.post(
        "/api/chat",
        json={
            "session_id": session_id,
            "message": "Saya punya Rp30.000, ingin makanan pedas plus minum",
        },
    )
    assert chat_res.status_code == 200
    chat_data = chat_res.json()
    assert chat_data["order"] is not None
    assert chat_data["order"]["status"] == "DRAFT"
    assert chat_data["order"]["total_amount"] <= 30000
    chosen_ids = {item["menu_id"] for item in chat_data["order"]["items"]}
    assert 2 not in chosen_ids  # Bakso stok 0 tidak boleh dipilih

    # Tahap 2A: Batalkan menghapus draf dan reset ke "Belum ada pesanan"
    cancel_res = client.post("/api/orders/cancel", json={"session_id": session_id})
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status_label"] == "Belum ada pesanan"
    status_after_cancel = client.get(f"/api/orders/status?session_id={session_id}").json()
    assert status_after_cancel["has_order"] is False
    assert status_after_cancel["status_label"] == "Belum ada pesanan"

    # Buat draf ulang lalu Tahap 2B: Konfirmasi & Bayar -> PENDING_PAYMENT + Snap Token
    chat_res_2 = client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "Pesan ayam geprek pedas plus es teh manis 30rb"},
    )
    assert chat_res_2.status_code == 200
    confirm_res = client.post("/api/orders/confirm", json={"session_id": session_id})
    assert confirm_res.status_code == 200
    confirm_data = confirm_res.json()
    assert confirm_data["order"]["status"] == "PENDING_PAYMENT"
    assert confirm_data["snap_token"].startswith("snap-tok-ANGSA-")
    order_code = confirm_data["order"]["order_code"]
    order_id = confirm_data["order"]["id"]
    gross_amount = f"{confirm_data['order']['total_amount']}.00"

    # Tahap 3: Midtrans Webhook Signature Verification (gagal 403 vs sukses 200)
    bad_webhook = client.post(
        "/api/webhooks/midtrans",
        json={
            "order_id": order_code,
            "status_code": "200",
            "gross_amount": gross_amount,
            "transaction_status": "settlement",
            "signature_key": "invalid-signature",
        },
    )
    assert bad_webhook.status_code == 403

    valid_sig = hashlib.sha512(
        f"{order_code}200{gross_amount}SB-Mid-server-TESTKEY".encode("utf-8")
    ).hexdigest()
    good_webhook = client.post(
        "/api/webhooks/midtrans",
        json={
            "order_id": order_code,
            "status_code": "200",
            "gross_amount": gross_amount,
            "transaction_status": "settlement",
            "payment_type": "qris",
            "transaction_id": "tx-123",
            "signature_key": valid_sig,
        },
    )
    assert good_webhook.status_code == 200
    assert good_webhook.json()["order_status"] == "PAID"
    assert good_webhook.json()["newly_paid"] is True
    assert len(telegram_messages) == 1
    assert "Dapur Angsa" in telegram_messages[0]
    assert repo.menus[0]["stock"] == 9  # stok berkurang 1

    # Webhook duplikat harus idempotent (stok tidak berkurang lagi & telegram tidak ganda)
    dup_webhook = client.post(
        "/api/webhooks/midtrans",
        json={
            "order_id": order_code,
            "status_code": "200",
            "gross_amount": gross_amount,
            "transaction_status": "settlement",
            "signature_key": valid_sig,
        },
    )
    assert dup_webhook.status_code == 200
    assert dup_webhook.json()["newly_paid"] is False
    assert repo.menus[0]["stock"] == 9
    assert len(telegram_messages) == 1

    # Tahap 4: Dashboard Angsa status progression PAID -> COOKING -> READY -> COMPLETED
    dash_orders = client.get("/api/dashboard/orders").json()
    assert dash_orders["counts"]["PAID"] == 1

    # Lompat status langsung PAID -> READY harus ditolak 400
    invalid_jump = client.patch(f"/api/orders/{order_id}/status", json={"status": "READY"})
    assert invalid_jump.status_code == 400

    for next_status in ("COOKING", "READY", "COMPLETED"):
        upd = client.patch(f"/api/orders/{order_id}/status", json={"status": next_status})
        assert upd.status_code == 200
        assert upd.json()["status"] == next_status

    assert len(telegram_messages) == 4  # 1 struk PAID + 3 update progres dapur
    final_customer_status = client.get(f"/api/orders/status?session_id={session_id}").json()
    assert final_customer_status["order"]["status"] == "COMPLETED"
    get_settings.cache_clear()


def test_sql_and_n8n_workflows_validity():
    schema_text = (ROOT_DIR / "schema.sql").read_text(encoding="utf-8")
    seed_text = (ROOT_DIR / "seed.sql").read_text(encoding="utf-8")
    assert "CREATE OR REPLACE FUNCTION cosine_similarity" in schema_text
    assert "CREATE EXTENSION vector" not in schema_text
    assert "INSERT INTO menus" in seed_text
    assert "umkm" not in schema_text.lower()
    assert "umkm" not in seed_text.lower()

    wf_files = list((ROOT_DIR / "n8n" / "workflows").glob("*.json"))
    assert len(wf_files) == 4
    wf_by_name: dict[str, dict[str, Any]] = {}
    for wf in wf_files:
        content = wf.read_text(encoding="utf-8")
        assert "umkm" not in content.lower()
        data = json.loads(content)
        assert "nodes" in data and len(data["nodes"]) >= 3
        assert "connections" in data
        node_names = {n["name"] for n in data["nodes"]}
        for src_name, conn_group in data["connections"].items():
            assert src_name in node_names
            for branch in conn_group.get("main", []):
                for edge in branch:
                    assert edge["node"] in node_names
        wf_by_name[wf.name] = data

    wf03 = wf_by_name["03_angsa_live_event_bridge.json"]
    wf03_node_types = [n["type"] for n in wf03["nodes"]]
    assert wf03_node_types.count("n8n-nodes-base.wait") == 3
    assert any("kitchen-status-angsa" in json.dumps(n) for n in wf03["nodes"])

    wf04 = wf_by_name["04_angsa_kitchen_status_telegram.json"]
    assert "INSERT INTO chat_messages" in json.dumps(wf04["nodes"])


def test_n8n_notify_serializes_datetime_and_persists_status_chat(test_client, monkeypatch):
    client, _repo = test_client
    captured_n8n_calls: list[dict[str, Any]] = []

    class DummyResponse:
        status_code = 200
        text = '{"status":"received_by_n8n"}'

    def fake_post(_self, url, *, json=None, **_kwargs):
        # Pastikan body sudah 100% JSON-serializable oleh json.dumps standar
        encoded = json_dumps_strict(json)
        captured_n8n_calls.append({"url": url, "body": json_loads_strict(encoded)})
        return DummyResponse()

    json_dumps_strict = json.dumps
    json_loads_strict = json.loads

    monkeypatch.setenv("N8N_WEBHOOK_URL", "http://n8n:5678/webhook/angsa-events")
    monkeypatch.setenv("MIDTRANS_SERVER_KEY", "SB-Mid-server-TESTKEY")
    monkeypatch.setattr("httpx.Client.post", fake_post)
    monkeypatch.setattr(
        "app.services.embedding_service.embed_text",
        lambda _text, task_type="RETRIEVAL_QUERY": [0.9, 0.2, 0.1],
    )
    monkeypatch.setattr(
        "app.routers.api.create_snap_transaction",
        lambda order, _items: {
            "token": f"snap-tok-{order['order_code']}",
            "redirect_url": f"https://app.sandbox.midtrans.com/snap/v2/vtweb/{order['order_code']}",
        },
    )
    monkeypatch.setattr(
        "app.services.telegram_service.send_telegram_message",
        lambda _txt: True,
    )
    from app.config import get_settings
    get_settings.cache_clear()

    # Uji langsung notify_n8n dengan objek datetime
    ok = notify_n8n(
        "midtrans_paid",
        {"order_code": "ANGSA-DT-TEST", "paid_at": datetime.now(timezone.utc)},
    )
    assert ok is True
    assert isinstance(captured_n8n_calls[-1]["body"]["data"]["paid_at"], str)

    # Uji alur penuh + persistensi gelembung status di /api/chat/history
    session_id = "test-session-n8n-sync"
    client.post("/api/chat", json={"session_id": session_id, "message": "Pesan ayam geprek + es teh 30rb"})
    confirm_data = client.post("/api/orders/confirm", json={"session_id": session_id}).json()
    order_code = confirm_data["order"]["order_code"]
    order_id = confirm_data["order"]["id"]
    gross_amount = f"{confirm_data['order']['total_amount']}.00"
    valid_sig = hashlib.sha512(
        f"{order_code}200{gross_amount}SB-Mid-server-TESTKEY".encode("utf-8")
    ).hexdigest()

    wh_payload = {
        "order_id": order_code,
        "status_code": "200",
        "gross_amount": gross_amount,
        "transaction_status": "settlement",
        "payment_type": "bank_transfer",
        "transaction_id": "tx-999",
        "signature_key": valid_sig,
    }
    assert client.post("/api/webhooks/midtrans", json=wh_payload).status_code == 200
    # Duplikat webhook tidak boleh menggandakan gelembung PAID
    assert client.post("/api/webhooks/midtrans", json=wh_payload).status_code == 200

    for next_st in ("COOKING", "READY", "COMPLETED"):
        assert client.patch(f"/api/orders/{order_id}/status", json={"status": next_st}).status_code == 200

    events_sent = [c["body"]["event"] for c in captured_n8n_calls]
    assert "midtrans_paid" in events_sent
    assert events_sent.count("order_status_updated") == 3

    history = client.get(f"/api/chat/history?session_id={session_id}").json()["messages"]
    assistant_texts = [m["content"] for m in history if m["role"] == "assistant"]
    for marker in ("(PAID)", "(COOKING)", "(READY)", "(COMPLETED)"):
        matching = [t for t in assistant_texts if marker in t and order_code in t]
        assert len(matching) == 1

    get_settings.cache_clear()
