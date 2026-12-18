"""Pydantic schemas untuk request/response API dan Gemini Structured Output."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


OrderStatus = Literal[
    "DRAFT",
    "PENDING_PAYMENT",
    "PAID",
    "COOKING",
    "READY",
    "COMPLETED",
    "CANCELLED",
]


class RecommendedItemSchema(BaseModel):
    menu_id: int = Field(..., description="ID menu persis dari daftar menu yang tersedia")
    quantity: int = Field(..., ge=1, le=20, description="Jumlah porsi yang disarankan")


class GeminiConsultationSchema(BaseModel):
    reply_message: str = Field(
        ...,
        description="Balasan ramah dalam Bahasa Indonesia berisi rekomendasi paket menu, rincian harga, dan total.",
    )
    ai_summary: str = Field(
        ...,
        description="Ringkasan singkat paket pesanan (maks 1 kalimat).",
    )
    items: list[RecommendedItemSchema] = Field(
        default_factory=list,
        description="Daftar item menu berstok > 0 yang direkomendasikan sesuai anggaran.",
    )


class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=3, max_length=64)
    message: str = Field(..., min_length=1, max_length=1000)


class OrderItemOut(BaseModel):
    id: Optional[int] = None
    menu_id: int
    menu_name: str
    price: int
    quantity: int
    subtotal: int


class OrderOut(BaseModel):
    id: int
    order_code: str
    session_id: str
    customer_note: str = ""
    ai_summary: str = ""
    status: OrderStatus
    status_label: str
    total_amount: int
    snap_token: Optional[str] = None
    snap_redirect_url: Optional[str] = None
    payment_type: Optional[str] = None
    paid_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    items: list[OrderItemOut] = Field(default_factory=list)


class ChatResponse(BaseModel):
    reply: str
    order: Optional[OrderOut] = None
    vector_matches_count: int = 0


class OrderStatusResponse(BaseModel):
    has_order: bool
    status_label: str
    detail_label: str
    order: Optional[OrderOut] = None


class SessionActionRequest(BaseModel):
    session_id: str = Field(..., min_length=3, max_length=64)


class ConfirmOrderResponse(BaseModel):
    message: str
    order: OrderOut
    snap_token: str
    snap_redirect_url: Optional[str] = None


class CancelOrderResponse(BaseModel):
    message: str
    has_order: bool = False
    status_label: str = "Belum ada pesanan"
    detail_label: str = "Belum ada pesanan"


class UpdateOrderStatusRequest(BaseModel):
    status: Literal["COOKING", "READY", "COMPLETED"]


class DashboardOrdersResponse(BaseModel):
    orders: list[OrderOut]
    counts: dict[str, int]
