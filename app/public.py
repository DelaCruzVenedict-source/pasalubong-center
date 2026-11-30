"""Public pages (Home, Product, Chat), the chat API and uploaded-file serving."""
import uuid

from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_file

from .db import get_db, utcnow
from .images import resolve_upload
from .llm import LLMError, generate_reply, split_marker
from .prompts import build_system_prompt
from .security import client_ip

bp = Blueprint("public", __name__)

MAX_HISTORY = 10
MAX_ASSISTANT_CHARS = 4000
MAX_BODY_BYTES = 64 * 1024


def visible_products(db):
    return db.query("SELECT * FROM products WHERE is_visible = ? ORDER BY sort_order, id", (True,))


def visible_product(db, product_id):
    return db.one("SELECT * FROM products WHERE id = ? AND is_visible = ?", (product_id, True))


@bp.get("/healthz")
def healthz():
    get_db().scalar("SELECT 1")
    return jsonify(status="ok")


@bp.get("/")
def home():
    images = get_db().query("SELECT * FROM gallery_images ORDER BY sort_order, id")
    return render_template("home.html", images=images, active="home")


@bp.get("/products")
def products():
    return render_template("products.html", products=visible_products(get_db()), active="product")


@bp.get("/api/products")
def api_products():
    rows = visible_products(get_db())
    return jsonify(products=[
        {"id": p["id"], "name": p["name"], "description": p["description"], "price": float(p["price"]),
         "category": p["category"], "image": p["image_path"], "in_stock": p["in_stock"]} for p in rows
    ])


@bp.get("/chat")
def chat():
    db = get_db()
    product = None
    raw = request.args.get("product", "")
    if raw.isdigit():
        product = visible_product(db, int(raw))
    intent = "buy" if request.args.get("intent") == "buy" else "ask"
    cfg = current_app.config["APP_CFG"]
    store = db.one("SELECT * FROM store_settings WHERE id = 1")
    greeting = store["ai_greeting"] if store else "Hello! How can I help you?"
    if product:
        suggestions = [f"Tell me about {product['name']}", f"How much is {product['name']}?",
                       f"What is {product['name']} made of?", "How do I order?"]
    else:
        suggestions = ["What products do you sell?", "What's a good gift under 300 pesos?",
                       "Where is the store located?", "What are your opening hours?"]
    chat_config = {
        "greeting": greeting,
        "suggestions": suggestions,
        "maxLength": cfg["CHAT_MAX_MESSAGE_LENGTH"],
        "product": {"id": product["id"], "name": product["name"]} if product else None,
        "intent": intent,
    }
    return render_template("chat.html", chat_config=chat_config, active="chat")


def _bad(message, status=400):
    return jsonify(error=message), status


@bp.post("/api/chat")
def api_chat():
    cfg = current_app.config["APP_CFG"]
    allowed, retry_after = current_app.limiter.allow(("chat", client_ip()), cfg["CHAT_RATE_LIMIT_PER_MIN"], 60)
    if not allowed:
        resp = jsonify(error="You're sending messages too quickly. Please wait a moment and try again.")
        resp.status_code = 429
        resp.headers["Retry-After"] = str(retry_after)
        return resp
    if (request.content_length or 0) > MAX_BODY_BYTES:
        return _bad("Request too large.", 413)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _bad("Invalid request.")

    # --- validate input ------------------------------------------------------------------------
    max_len = cfg["CHAT_MAX_MESSAGE_LENGTH"]
    raw_messages = data.get("messages")
    if not isinstance(raw_messages, list) or not raw_messages or len(raw_messages) > 100:
        return _bad("Please type a message.")
    messages = []
    for m in raw_messages:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant") or not isinstance(m.get("content"), str):
            return _bad("Invalid message format.")
        text = m["content"].strip()
        if not text:
            return _bad("Please type a message.")
        limit = max_len if m["role"] == "user" else MAX_ASSISTANT_CHARS
        if len(text) > limit:
            return _bad(f"Your message is too long (maximum {max_len} characters).")
        messages.append({"role": m["role"], "content": text})
    messages = messages[-MAX_HISTORY:]
    while messages and messages[0]["role"] != "user":
        messages.pop(0)
    if not messages or messages[-1]["role"] != "user":
        return _bad("Please type a message.")

    session_id = data.get("sessionId")
    try:
        session_id = str(uuid.UUID(str(session_id)))
    except (ValueError, AttributeError, TypeError):
        return _bad("Invalid session.")

    db = get_db()
    product_id = data.get("productId")
    selected = None
    if product_id is not None:
        if isinstance(product_id, bool) or not isinstance(product_id, int):
            return _bad("Invalid product.")
        selected = visible_product(db, product_id)
        if selected is None:
            return _bad("That product is not available.")

    # --- build prompt from the CURRENT database contents and ask the LLM -----------------------
    store = db.one("SELECT * FROM store_settings WHERE id = 1")
    if store is None:
        current_app.logger.error("store_settings is empty; run `python -m app.manage seed`")
        return jsonify(error="Sorry, something went wrong. Please try again."), 500
    products = visible_products(db)
    system_prompt = build_system_prompt(store, products, selected)
    try:
        raw_reply = generate_reply(cfg, system_prompt, messages,
                                   context={"store": store, "products": products, "selected": selected})
    except LLMError:
        return jsonify(error="Sorry, something went wrong. Please try again."), 500

    reply, unanswered = split_marker(raw_reply)
    if not reply:
        reply = f"Sorry, I don't have that information. Please contact the store at {store['contact_number']}."

    try:
        db.insert(
            "INSERT INTO chat_logs (session_id, product_id, user_message, ai_reply, is_unanswered, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, selected["id"] if selected else None, messages[-1]["content"], reply, unanswered,
             db.ts(utcnow())),
        )
    except Exception:  # never fail the customer's answer because logging failed
        current_app.logger.exception("Could not write chat log")
    return jsonify(reply=reply)


@bp.get("/uploads/<path:filename>")
def uploads(filename):
    target = resolve_upload(current_app.config["APP_CFG"]["UPLOAD_DIR"], "/uploads/" + filename)
    if target is None or not target.is_file():
        abort(404)
    resp = send_file(target, max_age=3600)
    return resp
