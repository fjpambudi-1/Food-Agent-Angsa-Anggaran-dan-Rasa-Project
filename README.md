# 🍛 Food Agent Angsa

Aplikasi web full-stack pemesanan kuliner berbasis AI percakapan untuk **Dapur Angsa** menggunakan:
- **Backend**: Python (FastAPI)
- **Database & Vector Search**: PostgreSQL 17 (`DOUBLE PRECISION[]` + `cosine_similarity`)
- **AI & Embedding**: Google Gemini API (`google-genai` — `gemini-3.5-flash-lite` & `gemini-embedding-001`)
- **Pembayaran**: Midtrans Snap Sandbox + Webhook SHA-512
- **Notifikasi**: Telegram Bot API (`sendMessage`)
- **Otomasi & Deploy**: n8n Workflows + AWS EC2 + DuckDNS + Caddy HTTPS

---

## Menjalankan Secara Lokal (Windows + pgAdmin 4)

### 1. Setup Database di pgAdmin 4
1. Buka **pgAdmin 4**, buat database baru bernama `food_agent_angsa`.
2. Buka **Query Tool** pada `food_agent_angsa`, jalankan seluruh isi [`schema.sql`](./schema.sql).
3. Selanjutnya jalankan seluruh isi [`seed.sql`](./seed.sql) untuk mengisi katalog menu Dapur Angsa.

### 2. Konfigurasi `.env` & Install Dependensi
```powershell
copy .env.example .env
# Edit .env dan isi DATABASE_URL, GEMINI_API_KEY, MIDTRANS_*, TELEGRAM_*

uv venv
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
```

### 3. Generate Vector Embedding & Jalankan Server
```powershell
# (Opsional, otomatis berjalan saat startup FastAPI)
python -m app.services.embedding_service

# Jalankan server lokal
uvicorn app.main:app --reload
```
- **UI Pelanggan**: http://127.0.0.1:8000/
- **Dashboard Angsa**: http://127.0.0.1:8000/dashboard

---

## Deploy ke AWS EC2 + DuckDNS + n8n
Lihat panduan lengkap di [`deploy/DEPLOY_AWS_DUCKDNS.md`](./deploy/DEPLOY_AWS_DUCKDNS.md).
