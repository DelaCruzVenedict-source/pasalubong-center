"""Configuration loaded from environment variables (see .env.example and docs/DATA_DICTIONARY.md 5.8)."""
import os


def _int(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise RuntimeError(f"Environment variable {name} must be a whole number, got {raw!r}.")


def _bool(name, default=False):
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


def load_config():
    """Read every setting from the environment and return a plain dict."""
    return {
        "NODE_ENV": os.environ.get("NODE_ENV", "production").strip() or "production",
        "PORT": _int("PORT", 8000),
        "SITE_URL": os.environ.get("SITE_URL", "").strip(),
        "LLM_PROVIDER": os.environ.get("LLM_PROVIDER", "").strip().lower(),
        "LLM_API_KEY": os.environ.get("LLM_API_KEY", "").strip(),
        "LLM_MODEL": os.environ.get("LLM_MODEL", "").strip(),
        "LLM_BASE_URL": os.environ.get("LLM_BASE_URL", "").strip(),
        "DATABASE_URL": os.environ.get("DATABASE_URL", "").strip(),
        "SQLITE_PATH": os.environ.get("SQLITE_PATH", "").strip(),
        "ADMIN_USERNAME": os.environ.get("ADMIN_USERNAME", "").strip(),
        "ADMIN_PASSWORD": os.environ.get("ADMIN_PASSWORD", ""),
        "SESSION_SECRET": os.environ.get("SESSION_SECRET", ""),
        "UPLOAD_DIR": os.environ.get("UPLOAD_DIR", "").strip() or "/app/uploads",
        "MAX_UPLOAD_MB": _int("MAX_UPLOAD_MB", 5),
        "CHAT_RATE_LIMIT_PER_MIN": _int("CHAT_RATE_LIMIT_PER_MIN", 10),
        "CHAT_MAX_MESSAGE_LENGTH": _int("CHAT_MAX_MESSAGE_LENGTH", 500),
        "TIMEZONE": os.environ.get("TIMEZONE", "").strip() or "Asia/Manila",
        "COOKIE_SECURE": _bool("COOKIE_SECURE", False),
        "TRUST_PROXY": _bool("TRUST_PROXY", False),
    }


PROVIDERS = ("anthropic", "openai", "mock")


def validate_config(cfg):
    """Return a list of human-readable problems. Empty list means the config is fine."""
    problems = []
    if not cfg.get("SESSION_SECRET") or len(cfg["SESSION_SECRET"]) < 16:
        problems.append("SESSION_SECRET is missing or too short (use a long random string, at least 16 characters).")
    if not cfg.get("DATABASE_URL") and not cfg.get("SQLITE_PATH"):
        problems.append("DATABASE_URL is missing (PostgreSQL connection string). "
                        "Docker Compose builds it for you from the POSTGRES_* variables.")
    provider = cfg.get("LLM_PROVIDER")
    if not provider:
        problems.append(f"LLM_PROVIDER is missing (one of: {', '.join(PROVIDERS)}).")
    elif provider not in PROVIDERS:
        problems.append(f"LLM_PROVIDER={provider!r} is not supported (use one of: {', '.join(PROVIDERS)}).")
    elif provider != "mock":
        if not cfg.get("LLM_API_KEY"):
            problems.append("LLM_API_KEY is missing (needed when LLM_PROVIDER is not 'mock').")
        if not cfg.get("LLM_MODEL"):
            problems.append("LLM_MODEL is missing (needed when LLM_PROVIDER is not 'mock').")
    return problems
