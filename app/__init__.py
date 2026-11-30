"""Pasalubong Center website: public pages, AI chat and admin panel."""
import logging
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import load_config, validate_config
from .db import close_db, get_db
from .security import RateLimiter, csrf_token

FALLBACK_STORE = {
    "store_name": "Pasalubong Center", "address": "", "contact_number": "", "email": None, "opening_hours": "",
    "how_to_order": "", "payment_delivery_info": None, "social_links": {}, "logo_path": None,
    "ai_greeting": "Hello! How can I help you?",
}


def create_app(overrides=None):
    cfg = load_config()
    if overrides:
        cfg.update(overrides)
    problems = validate_config(cfg)
    if problems:
        raise RuntimeError("Configuration problems (check your .env file):\n - " + "\n - ".join(problems))

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = Flask(__name__)
    app.config["APP_CFG"] = cfg
    app.secret_key = cfg["SESSION_SECRET"]
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cfg["COOKIE_SECURE"],
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=cfg["MAX_UPLOAD_MB"] * 10 * 1024 * 1024,  # per-file limit is enforced separately
        JSON_SORT_KEYS=False,
    )
    if cfg["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.limiter = RateLimiter()
    app.teardown_appcontext(close_db)

    tz = ZoneInfo(cfg["TIMEZONE"])

    @app.template_filter("money")
    def money_filter(value):
        return "₱{:,.2f}".format(Decimal(str(value)))

    @app.template_filter("local_dt")
    def local_dt(value, fmt="%b %d, %Y %I:%M %p"):
        return value.astimezone(tz).strftime(fmt) if value else ""

    @app.context_processor
    def inject_globals():
        store = None
        try:
            store = get_db().one("SELECT * FROM store_settings WHERE id = 1")
        except Exception:  # database not ready yet: still render the page
            app.logger.exception("Could not load store settings")
        return {"store": store or FALLBACK_STORE, "csrf_token": csrf_token}

    from .admin import bp as admin_bp
    from .public import bp as public_bp
    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if request.path.startswith("/admin"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def wants_json():
        return request.path.startswith("/api/")

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(413)
    @app.errorhandler(429)
    def client_error(err):
        message = {
            400: getattr(err, "description", "Bad request."),
            404: "Page not found.",
            413: "That upload is too large.",
            429: "Too many requests. Please wait a moment.",
        }.get(err.code, "Error.")
        if wants_json():
            return jsonify(error=message), err.code
        return render_template("error.html", code=err.code, message=message), err.code

    @app.errorhandler(500)
    def server_error(err):
        app.logger.exception("Unhandled error")
        if wants_json():
            return jsonify(error="Sorry, something went wrong. Please try again."), 500
        return render_template("error.html", code=500, message="Something went wrong on our side."), 500

    return app
