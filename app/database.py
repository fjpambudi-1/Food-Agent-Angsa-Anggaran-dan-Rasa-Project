"""Pengelolaan connection pool PostgreSQL (kompatibel Windows & Linux)."""

from __future__ import annotations

import glob
import os
from pathlib import Path
from typing import Optional

if os.name == "nt":
    candidate_bins = [
        r"C:\Users\User\AIEN Project\PostgreSQL\bin",
        *glob.glob(r"C:\Program Files\PostgreSQL\*\bin"),
    ]
    for bin_dir in candidate_bins:
        if Path(bin_dir).joinpath("libpq.dll").exists():
            if bin_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = f"{bin_dir};{os.environ.get('PATH', '')}"
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(bin_dir)
            os.environ.setdefault("PSYCOPG_IMPL", "python")
            break

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import get_settings

_pool: Optional[ConnectionPool] = None


def init_pool(dsn: Optional[str] = None) -> ConnectionPool:
    """Inisialisasi pool koneksi sinkron thread-safe."""
    global _pool
    if _pool is not None:
        return _pool
    conn_str = dsn or get_settings().database_url
    _pool = ConnectionPool(
        conninfo=conn_str,
        min_size=1,
        max_size=10,
        open=True,
        kwargs={"row_factory": dict_row},
    )
    return _pool


def get_pool() -> ConnectionPool:
    """Ambil pool aktif, atau inisialisasi bila belum ada."""
    if _pool is None:
        return init_pool()
    return _pool


def close_pool() -> None:
    """Tutup connection pool saat shutdown aplikasi."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
