-- ============================================================================
-- Food Agent Angsa — PostgreSQL 17 Schema (pgAdmin 4 & Docker Ready)
-- Menggunakan native DOUBLE PRECISION[] + fungsi PL/pgSQL cosine_similarity
-- sehingga berjalan mulus tanpa ekstensi C pgvector eksternal.
-- ============================================================================

-- 1. Fungsi Cosine Similarity untuk Vector Search (768-dimensi Gemini Embedding)
CREATE OR REPLACE FUNCTION cosine_similarity(
    vec_a DOUBLE PRECISION[],
    vec_b DOUBLE PRECISION[]
)
RETURNS DOUBLE PRECISION
LANGUAGE plpgsql
IMMUTABLE
AS $$
DECLARE
    len_a INTEGER;
    len_b INTEGER;
    i INTEGER;
    dot_product DOUBLE PRECISION := 0.0;
    norm_a DOUBLE PRECISION := 0.0;
    norm_b DOUBLE PRECISION := 0.0;
    denom DOUBLE PRECISION;
BEGIN
    IF vec_a IS NULL OR vec_b IS NULL THEN
        RETURN 0.0;
    END IF;

    len_a := array_length(vec_a, 1);
    len_b := array_length(vec_b, 1);

    IF len_a IS NULL OR len_b IS NULL OR len_a <> len_b OR len_a = 0 THEN
        RETURN 0.0;
    END IF;

    FOR i IN 1..len_a LOOP
        dot_product := dot_product + (COALESCE(vec_a[i], 0.0) * COALESCE(vec_b[i], 0.0));
        norm_a := norm_a + (COALESCE(vec_a[i], 0.0) * COALESCE(vec_a[i], 0.0));
        norm_b := norm_b + (COALESCE(vec_b[i], 0.0) * COALESCE(vec_b[i], 0.0));
    END LOOP;

    denom := SQRT(norm_a) * SQRT(norm_b);
    IF denom = 0.0 THEN
        RETURN 0.0;
    END IF;

    RETURN dot_product / denom;
END;
$$;

-- 2. Tabel Katalog Menu Dapur Angsa + Vector Embedding
CREATE TABLE IF NOT EXISTS menus (
    id SERIAL PRIMARY KEY,
    name VARCHAR(120) NOT NULL UNIQUE,
    category VARCHAR(30) NOT NULL CHECK (category IN ('MAKANAN', 'MINUMAN', 'CAMILAN')),
    description TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price >= 0),
    stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    spice_level INTEGER NOT NULL DEFAULT 0 CHECK (spice_level BETWEEN 0 AND 5),
    tags TEXT NOT NULL DEFAULT '',
    embedding DOUBLE PRECISION[],
    embedding_updated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Tabel Pesanan Pelanggan
CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    order_code VARCHAR(64) NOT NULL UNIQUE,
    session_id VARCHAR(64) NOT NULL,
    customer_note TEXT NOT NULL DEFAULT '',
    ai_summary TEXT NOT NULL DEFAULT '',
    status VARCHAR(30) NOT NULL CHECK (
        status IN (
            'DRAFT',
            'PENDING_PAYMENT',
            'PAID',
            'COOKING',
            'READY',
            'COMPLETED',
            'CANCELLED'
        )
    ),
    total_amount INTEGER NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    snap_token TEXT,
    snap_redirect_url TEXT,
    payment_type VARCHAR(50),
    midtrans_transaction_id VARCHAR(100),
    paid_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Tabel Detail Item Pesanan
CREATE TABLE IF NOT EXISTS order_items (
    id SERIAL PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    menu_id INTEGER NOT NULL REFERENCES menus(id),
    menu_name VARCHAR(120) NOT NULL,
    price INTEGER NOT NULL CHECK (price >= 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0)
);

-- 5. Tabel Riwayat Chat Konsultasi Pelanggan
CREATE TABLE IF NOT EXISTS chat_messages (
    id SERIAL PRIMARY KEY,
    session_id VARCHAR(64) NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Indeks untuk performa query real-time & polling
CREATE INDEX IF NOT EXISTS idx_menus_stock_category
    ON menus (stock, category);

CREATE INDEX IF NOT EXISTS idx_orders_session_updated
    ON orders (session_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_orders_status_updated
    ON orders (status, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_order_items_order_id
    ON order_items (order_id);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session_created
    ON chat_messages (session_id, created_at ASC);
