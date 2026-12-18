# Panduan Deploy Food Agent Angsa + n8n ke AWS EC2 & DuckDNS

## 1. Persiapan Domain DuckDNS
1. Buka https://www.duckdns.org dan login.
2. Buat 2 subdomain (arah awal bisa diisi IP apa saja, nanti otomatis diperbarui container `duckdns`):
   - Subdomain aplikasi utama: mis. `angsa-food` (`https://angsa-food.duckdns.org`)
   - Subdomain n8n: mis. `angsa-n8n` (`https://angsa-n8n.duckdns.org`)
3. Salin **Token** akun DuckDNS Anda.

## 2. Konfigurasi AWS EC2
1. Launch instance **Ubuntu 24.04 LTS** (t3.small / t3.micro dengan swap minimal 2GB direkomendasikan).
2. Pada **Security Group (Inbound Rules)**, buka port berikut:
   - `22` (SSH dari IP Anda)
   - `80` (HTTP - wajib untuk validasi Let's Encrypt Caddy)
   - `443` (HTTPS - wajib untuk Midtrans Webhook & n8n)
3. SSH ke server EC2 lalu clone/upload folder proyek ini.

## 3. Jalankan Stack Produksi
```bash
chmod +x deploy/aws_setup.sh
./deploy/aws_setup.sh
newgrp docker

cp .env.example .env
nano .env
```
Isi minimal variabel berikut pada `.env`:
- `GEMINI_API_KEY`, `MIDTRANS_SERVER_KEY`, `MIDTRANS_CLIENT_KEY`
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
- `DUCKDNS_SUBDOMAIN=angsa-food`
- `N8N_DUCKDNS_SUBDOMAIN=angsa-n8n`
- `DUCKDNS_TOKEN=<token_duckdns_anda>`
- `ACME_EMAIL=<email_aktif_anda>`

Lalu jalankan semua layanan (`postgres`, `app`, `n8n`, `duckdns`, `caddy`):
```bash
docker compose up -d --build
docker compose logs -f caddy app duckdns
```

## 4. Hubungkan Midtrans Webhook & Impor Workflow n8n
1. **Midtrans Sandbox Dashboard** -> *Settings* -> *Configuration* -> *Payment Notification URL*:
   - Isi dengan: `https://<DUCKDNS_SUBDOMAIN>.duckdns.org/api/webhooks/midtrans`
2. **n8n** (`https://<N8N_DUCKDNS_SUBDOMAIN>.duckdns.org`):
   - Login, lalu impor keempat file JSON di folder `n8n/workflows/` dan pastikan semuanya berstatus **Active**:
     - `01_angsa_ai_consultation_vector.json`
     - `02_angsa_midtrans_telegram_kitchen.json`
     - `03_angsa_live_event_bridge.json` (menerima event `midtrans_paid` dari FastAPI & menjalankan progres dapur otomatis tiap 5 detik)
     - `04_angsa_kitchen_status_telegram.json` (memperbarui status `COOKING` → `READY` → `COMPLETED` di PostgreSQL, `chat_messages`, dan Telegram)
   - Buat credential **Postgres** di n8n mengarah ke host `db`, port `5432`, database `food_agent_angsa`.
3. **Verifikasi**:
   - UI Pelanggan: `https://<DUCKDNS_SUBDOMAIN>.duckdns.org/`
   - Dashboard Angsa: `https://<DUCKDNS_SUBDOMAIN>.duckdns.org/dashboard`
