"""Entrypoint FastAPI untuk Food Agent Angsa & Dashboard Angsa."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.database import close_pool, init_pool
from app.repository import FoodRepository
from app.routers.api import router as api_router
from app.routers.webhooks import router as webhooks_router
from app.services.embedding_service import sync_missing_embeddings

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        pool = init_pool()
        repo = FoodRepository(pool)
        synced = sync_missing_embeddings(repo)
        if synced:
            logger.info("Startup: %d menu berhasil di-embed ke PostgreSQL.", synced)
    except Exception as exc:
        logger.warning("Startup DB/Embedding check dilewati sementara: %s", exc)
    yield
    close_pool()


app = FastAPI(
    title="Food Agent Angsa",
    description="Asisten pemesanan kuliner berbasis Gemini, PostgreSQL Vector, Midtrans Snap, dan Telegram.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.include_router(api_router)
app.include_router(webhooks_router)


@app.get("/", response_class=HTMLResponse)
def customer_chat_page(request: Request):
    settings = get_settings()
    return TEMPLATES.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "midtrans_client_key": settings.midtrans_client_key,
            "midtrans_snap_js_url": settings.midtrans_snap_js_url,
        },
    )


@app.get("/dashboard", response_class=HTMLResponse)
def kitchen_dashboard_page(request: Request):
    return TEMPLATES.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={},
    )


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "Food Agent Angsa"}
