-- SQLite schema. Used ONLY for local development and the automated tests.
-- Production uses PostgreSQL (see ../pg/001_init.sql). Keep both files in sync.

CREATE TABLE products (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    name                      VARCHAR(120) NOT NULL,
    description               TEXT NOT NULL CHECK (length(description) <= 500),
    price                     NUMERIC NOT NULL CHECK (price >= 0),
    category                  VARCHAR(60),
    image_path                VARCHAR(255),
    ingredients_or_materials  TEXT,
    size_or_weight            VARCHAR(60),
    in_stock                  INTEGER NOT NULL DEFAULT 1,
    is_visible                INTEGER NOT NULL DEFAULT 1,
    sort_order                INTEGER NOT NULL DEFAULT 0,
    created_at                TEXT NOT NULL,
    updated_at                TEXT NOT NULL
);

CREATE TABLE store_settings (
    id                     INTEGER PRIMARY KEY CHECK (id = 1),
    store_name             VARCHAR(120) NOT NULL,
    address                TEXT NOT NULL,
    contact_number         VARCHAR(40) NOT NULL,
    email                  VARCHAR(120),
    opening_hours          TEXT NOT NULL,
    how_to_order           TEXT NOT NULL,
    payment_delivery_info  TEXT,
    social_links           TEXT,
    logo_path              VARCHAR(255),
    ai_greeting            TEXT NOT NULL,
    updated_at             TEXT NOT NULL
);

CREATE TABLE gallery_images (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    image_path  VARCHAR(255) NOT NULL,
    caption     VARCHAR(160),
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE admin_users (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    username       VARCHAR(50) NOT NULL UNIQUE CHECK (length(username) >= 3),
    password_hash  VARCHAR(255) NOT NULL,
    created_at     TEXT NOT NULL,
    last_login_at  TEXT
);

CREATE TABLE chat_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id     TEXT NOT NULL,
    product_id     INTEGER REFERENCES products(id) ON DELETE SET NULL,
    user_message   TEXT NOT NULL,
    ai_reply       TEXT NOT NULL,
    is_unanswered  INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL
);

CREATE INDEX idx_chat_logs_created_at ON chat_logs (created_at);
CREATE INDEX idx_chat_logs_product_id ON chat_logs (product_id);
CREATE INDEX idx_products_sort ON products (sort_order, id);
CREATE INDEX idx_gallery_sort ON gallery_images (sort_order, id);
