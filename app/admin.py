"""Admin panel (/admin). Every route here requires login: see the `guard` function."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db, utcnow
from .images import UploadError, delete_image, save_upload
from .security import check_csrf, client_ip

bp = Blueprint("admin", __name__)

PAGE_SIZE = 50
MAX_PRICE = Decimal("99999999.99")
_DUMMY_HASH = generate_password_hash("not-a-real-password")  # makes failed logins take the same time


# --- access control ------------------------------------------------------------------------------
def current_admin():
    if "admin" not in g:
        g.admin = None
        admin_id = session.get("admin_id")
        if admin_id:
            g.admin = get_db().one("SELECT id, username FROM admin_users WHERE id = ?", (admin_id,))
    return g.admin


@bp.before_request
def guard():
    """Runs before EVERY admin route: login is the only page that does not need a logged-in admin."""
    if request.endpoint != "admin.login" and current_admin() is None:
        session.pop("admin_id", None)
        return redirect(url_for("admin.login"))
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        check_csrf()


@bp.app_context_processor
def inject_admin():
    return {"admin_user": current_admin() if request.blueprint == "admin" else None}


def _tz():
    return ZoneInfo(current_app.config["APP_CFG"]["TIMEZONE"])


# --- login / logout --------------------------------------------------------------------------------
@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_admin():
        return redirect(url_for("admin.dashboard"))
    error = None
    if request.method == "POST":
        ok, _ = current_app.limiter.allow(("login", client_ip()), 8, 600)
        if not ok:
            abort(429)
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = get_db().one("SELECT * FROM admin_users WHERE username = ?", (username,))
        valid = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
        if user and valid:
            session.clear()  # new session id on login
            session["admin_id"] = user["id"]
            session.permanent = True
            db = get_db()
            db.execute("UPDATE admin_users SET last_login_at = ? WHERE id = ?", (db.ts(utcnow()), user["id"]))
            return redirect(url_for("admin.dashboard"))
        error = "Wrong username or password."
    return render_template("admin/login.html", error=error)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("admin.login"))


# --- dashboard -------------------------------------------------------------------------------------
@bp.get("/")
def dashboard():
    db = get_db()
    tz = _tz()
    now_local = datetime.now(tz)
    start_today = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    start_week = start_today - timedelta(days=start_today.weekday())  # Monday
    seven_days_ago = utcnow() - timedelta(days=7)

    def chats_since(dt):
        return db.scalar("SELECT COUNT(*) AS n FROM chat_logs WHERE created_at >= ?", (db.ts(dt),))

    stats = {
        "products": db.scalar("SELECT COUNT(*) AS n FROM products"),
        "out_of_stock": db.scalar("SELECT COUNT(*) AS n FROM products WHERE in_stock = ?", (False,)),
        "chats_today": chats_since(start_today),
        "chats_week": chats_since(start_week),
        "unanswered_week": db.scalar(
            "SELECT COUNT(*) AS n FROM chat_logs WHERE is_unanswered = ? AND created_at >= ?",
            (True, db.ts(seven_days_ago))),
    }
    return render_template("admin/dashboard.html", stats=stats, active="dashboard")


# --- products --------------------------------------------------------------------------------------
def _renumber_products(db, ordered_ids):
    for position, pid in enumerate(ordered_ids, start=1):
        db.execute("UPDATE products SET sort_order = ? WHERE id = ?", (position, pid))


@bp.get("/products")
def products():
    q = (request.args.get("q") or "").strip()
    db = get_db()
    if q:
        like = f"%{q.lower()}%"
        rows = db.query("SELECT * FROM products WHERE LOWER(name) LIKE ? OR LOWER(COALESCE(category, '')) LIKE ? "
                        "ORDER BY sort_order, id", (like, like))
    else:
        rows = db.query("SELECT * FROM products ORDER BY sort_order, id")
    return render_template("admin/products.html", products=rows, q=q, active="products")


def _parse_product_form(form):
    errors = {}
    name = (form.get("name") or "").strip()
    description = (form.get("description") or "").strip()
    category = (form.get("category") or "").strip() or None
    ingredients = (form.get("ingredients_or_materials") or "").strip() or None
    size = (form.get("size_or_weight") or "").strip() or None
    if not name:
        errors["name"] = "Name is required."
    elif len(name) > 120:
        errors["name"] = "Name must be 120 characters or less."
    if not description:
        errors["description"] = "Description is required."
    elif len(description) > 500:
        errors["description"] = "Description must be 500 characters or less."
    if category and len(category) > 60:
        errors["category"] = "Category must be 60 characters or less."
    if size and len(size) > 60:
        errors["size_or_weight"] = "Size/weight must be 60 characters or less."
    price = None
    try:
        price = Decimal((form.get("price") or "").strip().replace(",", ""))
        if not price.is_finite() or price < 0 or price > MAX_PRICE:
            raise InvalidOperation
        price = price.quantize(Decimal("0.01"))
    except InvalidOperation:
        errors["price"] = "Enter a valid price, for example 150 or 149.50."
    clean = {
        "name": name, "description": description, "price": price, "category": category,
        "ingredients_or_materials": ingredients, "size_or_weight": size,
        "in_stock": form.get("in_stock") == "on", "is_visible": form.get("is_visible") == "on",
    }
    return clean, errors


@bp.route("/products/new", methods=["GET", "POST"])
def product_new():
    return _product_form(None)


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
def product_edit(product_id):
    return _product_form(product_id)


def _product_form(product_id):
    db = get_db()
    cfg = current_app.config["APP_CFG"]
    existing = db.one("SELECT * FROM products WHERE id = ?", (product_id,)) if product_id else None
    if product_id and existing is None:
        abort(404)

    if request.method == "GET":
        values = existing or {"in_stock": True, "is_visible": True}
        return render_template("admin/product_form.html", product=existing, values=values, errors={}, active="products")

    clean, errors = _parse_product_form(request.form)
    upload = request.files.get("image")
    new_image = None
    if not errors and upload and upload.filename:
        try:
            new_image = save_upload(upload, "products", cfg["UPLOAD_DIR"], cfg["MAX_UPLOAD_MB"])
        except UploadError as exc:
            errors["image"] = str(exc)
    if errors:
        values = dict(clean)
        values["price"] = request.form.get("price", "")
        return render_template("admin/product_form.html", product=existing, values=values, errors=errors,
                               active="products"), 400

    now = db.ts(utcnow())
    if existing is None:
        order = (db.scalar("SELECT COALESCE(MAX(sort_order), 0) AS m FROM products") or 0) + 1
        db.insert(
            "INSERT INTO products (name, description, price, category, image_path, ingredients_or_materials, "
            "size_or_weight, in_stock, is_visible, sort_order, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (clean["name"], clean["description"], clean["price"], clean["category"], new_image,
             clean["ingredients_or_materials"], clean["size_or_weight"], clean["in_stock"], clean["is_visible"],
             order, now, now))
        flash("Product added.", "ok")
    else:
        image_path = existing["image_path"]
        if new_image:
            delete_image(cfg["UPLOAD_DIR"], image_path)
            image_path = new_image
        elif request.form.get("remove_image") == "on":
            delete_image(cfg["UPLOAD_DIR"], image_path)
            image_path = None
        db.execute(
            "UPDATE products SET name = ?, description = ?, price = ?, category = ?, image_path = ?, "
            "ingredients_or_materials = ?, size_or_weight = ?, in_stock = ?, is_visible = ?, updated_at = ? WHERE id = ?",
            (clean["name"], clean["description"], clean["price"], clean["category"], image_path,
             clean["ingredients_or_materials"], clean["size_or_weight"], clean["in_stock"], clean["is_visible"],
             now, product_id))
        flash("Product saved.", "ok")
    return redirect(url_for("admin.products"))


@bp.post("/products/<int:product_id>/toggle/<field>")
def product_toggle(product_id, field):
    if field not in ("in_stock", "is_visible"):
        abort(404)
    db = get_db()
    row = db.one("SELECT * FROM products WHERE id = ?", (product_id,))
    if row is None:
        abort(404)
    # `field` is whitelisted above, so it is safe to place in the SQL text
    db.execute(f"UPDATE products SET {field} = ?, updated_at = ? WHERE id = ?",
               (not row[field], db.ts(utcnow()), product_id))
    return redirect(url_for("admin.products"))


@bp.post("/products/<int:product_id>/move/<direction>")
def product_move(product_id, direction):
    db = get_db()
    ids = [r["id"] for r in db.query("SELECT id FROM products ORDER BY sort_order, id")]
    if product_id not in ids or direction not in ("up", "down"):
        abort(404)
    i = ids.index(product_id)
    j = i - 1 if direction == "up" else i + 1
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
        _renumber_products(db, ids)
    return redirect(url_for("admin.products"))


@bp.post("/products/<int:product_id>/delete")
def product_delete(product_id):
    db = get_db()
    row = db.one("SELECT * FROM products WHERE id = ?", (product_id,))
    if row is None:
        abort(404)
    delete_image(current_app.config["APP_CFG"]["UPLOAD_DIR"], row["image_path"])
    db.execute("DELETE FROM products WHERE id = ?", (product_id,))  # chat_logs.product_id becomes NULL
    flash(f"Deleted “{row['name']}”.", "ok")
    return redirect(url_for("admin.products"))


# --- gallery -----------------------------------------------------------------------------------------
@bp.get("/gallery")
def gallery():
    rows = get_db().query("SELECT * FROM gallery_images ORDER BY sort_order, id")
    return render_template("admin/gallery.html", images=rows, active="gallery")


@bp.post("/gallery/upload")
def gallery_upload():
    cfg = current_app.config["APP_CFG"]
    db = get_db()
    files = [f for f in request.files.getlist("images") if f and f.filename][:10]
    caption = (request.form.get("caption") or "").strip()[:160] or None
    if not files:
        flash("Please choose at least one photo.", "error")
        return redirect(url_for("admin.gallery"))
    order = db.scalar("SELECT COALESCE(MAX(sort_order), 0) AS m FROM gallery_images") or 0
    added = 0
    for f in files:
        try:
            path = save_upload(f, "gallery", cfg["UPLOAD_DIR"], cfg["MAX_UPLOAD_MB"])
        except UploadError as exc:
            flash(f"{f.filename}: {exc}", "error")
            continue
        order += 1
        db.insert("INSERT INTO gallery_images (image_path, caption, sort_order, created_at) VALUES (?, ?, ?, ?)",
                  (path, caption, order, db.ts(utcnow())))
        added += 1
    if added:
        flash(f"{added} photo(s) added.", "ok")
    return redirect(url_for("admin.gallery"))


@bp.post("/gallery/<int:image_id>/caption")
def gallery_caption(image_id):
    db = get_db()
    caption = (request.form.get("caption") or "").strip()[:160] or None
    if not db.execute("UPDATE gallery_images SET caption = ? WHERE id = ?", (caption, image_id)):
        abort(404)
    flash("Caption saved.", "ok")
    return redirect(url_for("admin.gallery"))


@bp.post("/gallery/<int:image_id>/move/<direction>")
def gallery_move(image_id, direction):
    db = get_db()
    ids = [r["id"] for r in db.query("SELECT id FROM gallery_images ORDER BY sort_order, id")]
    if image_id not in ids or direction not in ("up", "down"):
        abort(404)
    i = ids.index(image_id)
    j = i - 1 if direction == "up" else i + 1
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
        for position, gid in enumerate(ids, start=1):
            db.execute("UPDATE gallery_images SET sort_order = ? WHERE id = ?", (position, gid))
    return redirect(url_for("admin.gallery"))


@bp.post("/gallery/<int:image_id>/delete")
def gallery_delete(image_id):
    db = get_db()
    row = db.one("SELECT * FROM gallery_images WHERE id = ?", (image_id,))
    if row is None:
        abort(404)
    delete_image(current_app.config["APP_CFG"]["UPLOAD_DIR"], row["image_path"])
    db.execute("DELETE FROM gallery_images WHERE id = ?", (image_id,))
    flash("Photo deleted.", "ok")
    return redirect(url_for("admin.gallery"))


# --- store settings -----------------------------------------------------------------------------------
SOCIAL_KEYS = ("facebook", "instagram", "tiktok")


@bp.route("/settings", methods=["GET", "POST"])
def settings():
    db = get_db()
    cfg = current_app.config["APP_CFG"]
    store = db.one("SELECT * FROM store_settings WHERE id = 1")
    if request.method == "GET":
        return render_template("admin/settings.html", values=store, errors={}, active="settings")

    f = request.form
    values = {k: (f.get(k) or "").strip() for k in
              ("store_name", "address", "contact_number", "email", "opening_hours", "how_to_order",
               "payment_delivery_info", "ai_greeting")}
    values["social_links"] = {k: (f.get(f"social_{k}") or "").strip() for k in SOCIAL_KEYS}
    errors = {}
    limits = {"store_name": 120, "contact_number": 40, "email": 120}
    for key in ("store_name", "address", "contact_number", "opening_hours", "how_to_order", "ai_greeting"):
        if not values[key]:
            errors[key] = "This field is required."
    for key, limit in limits.items():
        if len(values[key]) > limit:
            errors[key] = f"Maximum {limit} characters."
    for key, url in values["social_links"].items():
        if url and not url.lower().startswith(("http://", "https://")):
            errors[f"social_{key}"] = "Links must start with http:// or https://"
    logo_upload = request.files.get("logo")
    new_logo = None
    if not errors and logo_upload and logo_upload.filename:
        try:
            new_logo = save_upload(logo_upload, "site", cfg["UPLOAD_DIR"], cfg["MAX_UPLOAD_MB"])
        except UploadError as exc:
            errors["logo"] = str(exc)
    if errors:
        values["logo_path"] = store["logo_path"] if store else None
        return render_template("admin/settings.html", values=values, errors=errors, active="settings"), 400

    logo_path = store["logo_path"] if store else None
    if new_logo:
        delete_image(cfg["UPLOAD_DIR"], logo_path)
        logo_path = new_logo
    social = {k: v for k, v in values["social_links"].items() if v}
    args = (values["store_name"], values["address"], values["contact_number"], values["email"] or None,
            values["opening_hours"], values["how_to_order"], values["payment_delivery_info"] or None,
            db.json_param(social), logo_path, values["ai_greeting"], db.ts(utcnow()))
    if store:
        db.execute("UPDATE store_settings SET store_name = ?, address = ?, contact_number = ?, email = ?, "
                   "opening_hours = ?, how_to_order = ?, payment_delivery_info = ?, social_links = ?, logo_path = ?, "
                   "ai_greeting = ?, updated_at = ? WHERE id = 1", args)
    else:
        db.execute("INSERT INTO store_settings (id, store_name, address, contact_number, email, opening_hours, "
                   "how_to_order, payment_delivery_info, social_links, logo_path, ai_greeting, updated_at) "
                   "VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", args)
    flash("Store settings saved. The chat assistant uses them right away.", "ok")
    return redirect(url_for("admin.settings"))


# --- chat logs -----------------------------------------------------------------------------------------
def _local_day_start(text, tz):
    try:
        d = datetime.strptime(text, "%Y-%m-%d")
    except (ValueError, TypeError):
        return None
    return d.replace(tzinfo=tz).astimezone(timezone.utc)


@bp.get("/logs")
def logs():
    db = get_db()
    tz = _tz()
    date_from, date_to = request.args.get("date_from", ""), request.args.get("date_to", "")
    product = request.args.get("product", "")
    unanswered = request.args.get("unanswered") == "1"
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1

    where, params = [], []
    start = _local_day_start(date_from, tz)
    if start:
        where.append("l.created_at >= ?")
        params.append(db.ts(start))
    end = _local_day_start(date_to, tz)
    if end:
        where.append("l.created_at < ?")
        params.append(db.ts(end + timedelta(days=1)))
    if product == "general":
        where.append("l.product_id IS NULL")
    elif product.isdigit():
        where.append("l.product_id = ?")
        params.append(int(product))
    if unanswered:
        where.append("l.is_unanswered = ?")
        params.append(True)
    clause = (" WHERE " + " AND ".join(where)) if where else ""

    total = db.scalar(f"SELECT COUNT(*) AS n FROM chat_logs l{clause}", params)
    rows = db.query(
        "SELECT l.*, p.name AS product_name FROM chat_logs l LEFT JOIN products p ON p.id = l.product_id"
        f"{clause} ORDER BY l.created_at DESC, l.id DESC LIMIT ? OFFSET ?",
        params + [PAGE_SIZE, (page - 1) * PAGE_SIZE])
    product_options = db.query("SELECT id, name FROM products ORDER BY name")
    filters = {"date_from": date_from, "date_to": date_to, "product": product, "unanswered": "1" if unanswered else ""}
    pages = max(1, -(-total // PAGE_SIZE))
    return render_template("admin/logs.html", rows=rows, total=total, page=page, pages=pages, filters=filters,
                           product_options=product_options, active="logs")


@bp.post("/logs/delete")
def logs_delete():
    try:
        days = int(request.form.get("days", ""))
    except ValueError:
        days = 0
    if days < 1:
        flash("Enter a number of days (1 or more).", "error")
        return redirect(url_for("admin.logs"))
    db = get_db()
    cutoff = utcnow() - timedelta(days=days)
    n = db.execute("DELETE FROM chat_logs WHERE created_at < ?", (db.ts(cutoff),))
    flash(f"Deleted {n} chat log(s) older than {days} day(s).", "ok")
    return redirect(url_for("admin.logs"))


# --- password --------------------------------------------------------------------------------------------
@bp.route("/password", methods=["GET", "POST"])
def password():
    errors = {}
    if request.method == "POST":
        db = get_db()
        user = db.one("SELECT * FROM admin_users WHERE id = ?", (current_admin()["id"],))
        current, new, confirm = (request.form.get(k) or "" for k in ("current", "new", "confirm"))
        if not check_password_hash(user["password_hash"], current):
            errors["current"] = "Your current password is not correct."
        if len(new) < 8:
            errors["new"] = "Use at least 8 characters."
        elif new != confirm:
            errors["confirm"] = "The two new passwords do not match."
        if not errors:
            db.execute("UPDATE admin_users SET password_hash = ? WHERE id = ?", (generate_password_hash(new), user["id"]))
            flash("Password changed.", "ok")
            return redirect(url_for("admin.dashboard"))
    return render_template("admin/password.html", errors=errors, active="password"), (400 if errors else 200)
