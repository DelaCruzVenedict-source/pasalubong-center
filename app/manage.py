"""Command line tasks.

    python -m app.manage migrate          create/upgrade database tables
    python -m app.manage seed             first-run sample data + first admin account (safe to repeat)
    python -m app.manage all              migrate + seed (this is what the Docker container runs on start)
    python -m app.manage reset-admin      set the password of ADMIN_USERNAME to ADMIN_PASSWORD (creates it if missing)
"""
import sys
import time
from pathlib import Path

from werkzeug.security import generate_password_hash

from . import db as dbmod
from .config import load_config
from .images import make_logo, make_placeholder

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

SAMPLE_PRODUCTS = [
    # name, category, price, description, ingredients, size, placeholder colour
    ("Dried Squid (Pusit)", "Snacks", "120.00",
     "Sun-dried squid, salty and crunchy when fried. Best with spiced vinegar.",
     "Squid, salt", "250 g pack", (150, 112, 70)),
    ("Banana Chips", "Snacks", "65.00",
     "Thin slices of saba banana, fried until crisp and lightly sweetened.",
     "Saba banana, coconut oil, sugar", "150 g pack", (200, 150, 40)),
    ("Dried Mango", "Snacks", "150.00",
     "Soft, chewy dried mango slices made from sweet ripe mangoes.",
     "Mango, sugar", "100 g pack", (214, 120, 30)),
    ("Peanut Brittle", "Snacks", "55.00",
     "Crunchy peanut brittle made the traditional way.",
     "Peanuts, sugar, butter", "120 g pack", (170, 100, 60)),
    ("Handwoven Bag", "Handicrafts", "450.00",
     "A sturdy handwoven bag made by local weavers. Good for market trips and as a gift.",
     "Natural woven fibers, cotton lining", "Medium, 30 x 25 cm", (96, 120, 90)),
    ("Native Basket", "Handicrafts", "280.00",
     "A small woven basket for fruit, bread or home decoration.",
     "Natural woven fibers", "Small, 20 cm wide", (120, 96, 70)),
]

SAMPLE_STORE = {
    "store_name": "Pasalubong Center",
    "address": "Sample address - edit this in Admin > Store settings",
    "contact_number": "09XX XXX XXXX",
    "email": None,
    "opening_hours": "Mon-Sat, 8:00 AM - 5:00 PM (sample - edit in Admin)",
    "how_to_order": ("Visit the store, or call or message us with the product name and quantity. "
                     "We will confirm availability and the total price. (Sample text - edit in Admin.)"),
    "payment_delivery_info": "Sample text - edit in Admin > Store settings.",
    "ai_greeting": ("Hello! I'm the Pasalubong Center assistant. Ask me about our products, prices, "
                    "opening hours or how to order."),
}


def migrate(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version VARCHAR(100) PRIMARY KEY)")
    applied = {r["version"] for r in conn.query("SELECT version FROM schema_migrations")}
    folder = MIGRATIONS_DIR / ("pg" if conn.dialect == "pg" else "sqlite")
    ran = []
    for path in sorted(folder.glob("*.sql")):
        if path.stem in applied:
            continue
        conn.run_script(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (path.stem,))
        ran.append(path.stem)
    return ran


def seed(conn, cfg):
    """Idempotent: sample data only on the very first run, admin account only if none exists."""
    now = conn.ts(dbmod.utcnow())
    upload_dir = cfg["UPLOAD_DIR"]
    created = []

    if conn.one("SELECT id FROM store_settings WHERE id = 1") is None:
        logo = make_logo(upload_dir)
        s = SAMPLE_STORE
        conn.execute(
            "INSERT INTO store_settings (id, store_name, address, contact_number, email, opening_hours, how_to_order, "
            "payment_delivery_info, social_links, logo_path, ai_greeting, updated_at) "
            "VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (s["store_name"], s["address"], s["contact_number"], s["email"], s["opening_hours"], s["how_to_order"],
             s["payment_delivery_info"], conn.json_param({}), logo, s["ai_greeting"], now),
        )
        created.append("store settings")

        for i, (name, cat, price, desc, ingr, size, colour) in enumerate(SAMPLE_PRODUCTS, start=1):
            img = make_placeholder(upload_dir, "products", f"sample-{i}.webp", name.replace(" (", "\n("), colour)
            conn.insert(
                "INSERT INTO products (name, description, price, category, image_path, ingredients_or_materials, "
                "size_or_weight, in_stock, is_visible, sort_order, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (name, desc, price, cat, img, ingr, size, True, True, i, now, now),
            )
        created.append(f"{len(SAMPLE_PRODUCTS)} sample products")

        captions = ["Store entrance (sample photo)", "Inside the store (sample photo)", "Our shelves (sample photo)"]
        colours = [(48, 69, 59), (121, 103, 86), (17, 136, 117)]
        for i, (cap, colour) in enumerate(zip(captions, colours), start=1):
            img = make_placeholder(upload_dir, "gallery", f"sample-{i}.webp", f"Sample photo {i}\nreplace in Admin > Gallery",
                                   colour, size=(1200, 900))
            conn.insert("INSERT INTO gallery_images (image_path, caption, sort_order, created_at) VALUES (?, ?, ?, ?)",
                        (img, cap, i, now))
        created.append("3 sample gallery photos")

    if conn.scalar("SELECT COUNT(*) AS n FROM admin_users") == 0:
        username, password = cfg["ADMIN_USERNAME"], cfg["ADMIN_PASSWORD"]
        if not username or len(username) < 3 or len(password) < 8:
            raise SystemExit("ADMIN_USERNAME (3+ characters) and ADMIN_PASSWORD (8+ characters) must be set "
                             "in your .env file to create the first admin account.")
        conn.insert("INSERT INTO admin_users (username, password_hash, created_at) VALUES (?, ?, ?)",
                    (username, generate_password_hash(password), now))
        created.append(f"admin account '{username}'")
    return created


def reset_admin(conn, cfg):
    username, password = cfg["ADMIN_USERNAME"], cfg["ADMIN_PASSWORD"]
    if not username or len(username) < 3 or len(password) < 8:
        raise SystemExit("Set ADMIN_USERNAME (3+ characters) and ADMIN_PASSWORD (8+ characters) in .env first.")
    pw = generate_password_hash(password)
    if conn.execute("UPDATE admin_users SET password_hash = ? WHERE username = ?", (pw, username)):
        return f"Password updated for '{username}'."
    conn.insert("INSERT INTO admin_users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, pw, conn.ts(dbmod.utcnow())))
    return f"Admin account '{username}' created."


def _connect_with_retry(cfg, attempts=15):
    """The database container may need a few seconds after 'healthy'; retry briefly."""
    for i in range(attempts):
        try:
            return dbmod.connect(cfg)
        except Exception as exc:  # noqa: BLE001
            if i == attempts - 1:
                raise
            print(f"Waiting for the database ({exc.__class__.__name__})...", flush=True)
            time.sleep(2)


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    command = argv[0] if argv else "all"
    cfg = load_config()
    conn = _connect_with_retry(cfg)
    try:
        if command in ("migrate", "all"):
            ran = migrate(conn)
            print("Migrations applied:", ", ".join(ran) if ran else "none (already up to date)")
        if command in ("seed", "all"):
            created = seed(conn, cfg)
            print("Seed created:", ", ".join(created) if created else "nothing (already set up)")
        if command == "reset-admin":
            print(reset_admin(conn, cfg))
        if command not in ("migrate", "seed", "all", "reset-admin"):
            raise SystemExit(__doc__)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
