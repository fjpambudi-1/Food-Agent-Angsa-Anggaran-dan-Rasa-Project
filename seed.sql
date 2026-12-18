-- ============================================================================
-- Food Agent Angsa — Seed Data Katalog Menu Dapur Angsa
-- Idempotent (aman dijalankan berulang kali di pgAdmin 4)
-- Catatan: Setelah menjalankan seed.sql, nyalakan FastAPI atau jalankan
-- `python -m app.services.embedding_service` untuk mengisi kolom vector embedding.
-- ============================================================================

INSERT INTO menus (name, category, description, price, stock, spice_level, tags)
VALUES
    -- MAKANAN (Pedas & Gurih)
    (
        'Ayam Geprek Sambal Bawang + Nasi',
        'MAKANAN',
        'Ayam goreng tepung renyah digeprek dengan sambal bawang pedas nendang dan nasi putih hangat.',
        18000,
        25,
        4,
        'pedas, ayam, geprek, nasi, sambal bawang, mengenyangkan, makan siang, favorit'
    ),
    (
        'Nasi Goreng Kampung Pedas',
        'MAKANAN',
        'Nasi goreng bumbu terasi tradisional dengan telur orak-arik, suwiran ayam, acar, dan cabai rawit.',
        20000,
        20,
        4,
        'pedas, nasi goreng, telur, ayam, hangat, gurih, malam'
    ),
    (
        'Mie Goreng Jawa Spesial Pedas',
        'MAKANAN',
        'Mie goreng manis gurih pedas dengan sawi, kol, bakso iris, telur, dan taburan bawang goreng.',
        17000,
        18,
        3,
        'pedas, mie, bakso, telur, gurih, hemat'
    ),
    (
        'Seblak Ceker Komplit Mercon',
        'MAKANAN',
        'Seblak kuah kencur pedas level mercon berisi kerupuk, makaroni, ceker empuk, bakso, dan sosis.',
        16000,
        15,
        5,
        'sangat pedas, mercon, berkuah, seblak, ceker, kencur, hangat'
    ),
    (
        'Nasi Ayam Bakar Madu',
        'MAKANAN',
        'Ayam bakar olesan madu kecap manis gurih disajikan dengan nasi hangat, lalapan, dan sambal terasi.',
        23000,
        14,
        1,
        'tidak pedas, manis, gurih, ayam bakar, nasi, madu'
    ),
    (
        'Rice Bowl Ayam Sambal Matah',
        'MAKANAN',
        'Nasi pulen dengan potongan ayam crispy dan siraman sambal matah segar khas Bali.',
        22000,
        16,
        3,
        'pedas segar, rice bowl, ayam crispy, sambal matah, praktis'
    ),
    (
        'Soto Ayam Lamongan + Nasi',
        'MAKANAN',
        'Kuah kaldu kuning gurih beraroma koya dengan suwiran ayam, soun, telur rebus, dan nasi.',
        19000,
        12,
        1,
        'berkuah, hangat, tidak pedas, soto, ayam, sehat'
    ),
    (
        'Nasi Rendang Sapi Angsa',
        'MAKANAN',
        'Daging sapi empuk dimasak bumbu rendang rempah kaya rasa lengkap dengan nasi dan daun singkong.',
        28000,
        10,
        2,
        'daging sapi, rendang, premium, mengenyangkan, gurih, sedikit pedas'
    ),
    (
        'Bakso Urat Kuah Pedas',
        'MAKANAN',
        'Semangkuk bakso urat kenyal dengan tahu, mie kuning, sawi, dan sambal rawit segar.',
        18000,
        0,
        4,
        'pedas, bakso, berkuah, stok habis'
    ),

    -- MINUMAN
    (
        'Es Teh Manis Jumbo',
        'MINUMAN',
        'Teh melati seduh segar dengan gula pasir murni dan es batu melimpah, pas meredakan pedas.',
        5000,
        50,
        0,
        'minuman, dingin, manis, segar, murah, es teh'
    ),
    (
        'Es Jeruk Peras Segar',
        'MINUMAN',
        'Perasan jeruk pontianak asli dingin menyegarkan, kaya vitamin C dan cocok teman makanan pedas.',
        8000,
        35,
        0,
        'minuman, dingin, asam manis, segar, jeruk, vitamin c'
    ),
    (
        'Es Lemon Tea',
        'MINUMAN',
        'Perpaduan teh hitam wangi dan perasan lemon segar dengan sensasi dingin menyegarkan.',
        9000,
        30,
        0,
        'minuman, dingin, segar, lemon, teh'
    ),
    (
        'Es Kopi Susu Gula Aren Angsa',
        'MINUMAN',
        'Espresso robusta house blend dengan susu segar creamy dan gula aren organik.',
        15000,
        22,
        0,
        'minuman, kopi, manis, creamy, dingin, kekinian'
    ),
    (
        'Air Mineral Dingin 600ml',
        'MINUMAN',
        'Air mineral kemasan dingin untuk hidrasi cepat dan hemat.',
        4000,
        60,
        0,
        'minuman, tawar, sehat, hemat, dingin, air putih'
    ),

    -- CAMILAN
    (
        'Tahu Crispy Cabai Garam',
        'CAMILAN',
        'Potongan tahu renyah ditumis dengan bawang putih goreng, daun bawang, dan irisan cabai rawit.',
        10000,
        24,
        3,
        'camilan, pedas, gurih, renyah, tahu, hemat'
    ),
    (
        'Pisang Goreng Cokelat Keju',
        'CAMILAN',
        'Pisang kepok manis goreng renyah dengan topping meses cokelat dan parutan keju melimpah.',
        12000,
        18,
        0,
        'camilan, manis, pisang, cokelat, keju, dessert'
    ),
    (
        'Tempe Mendoan Hangat (Isi 3)',
        'CAMILAN',
        'Tempe mendoan goreng setengah matang lembut gurih disajikan dengan sambal kecap rawit.',
        8000,
        25,
        2,
        'camilan, gurih, hangat, tempe, murah, pelengkap'
    )
ON CONFLICT (name) DO UPDATE SET
    category = EXCLUDED.category,
    description = EXCLUDED.description,
    price = EXCLUDED.price,
    stock = EXCLUDED.stock,
    spice_level = EXCLUDED.spice_level,
    tags = EXCLUDED.tags;
