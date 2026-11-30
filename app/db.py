"""Tiny database layer.

Production uses PostgreSQL (psycopg 3). SQLite is supported ONLY for local development and the
automated tests, so the whole test-suite can run without a database server.

All SQL in the app is written with `?` placeholders; this layer converts them for PostgreSQL.
Never put a literal `?` or `%` inside an SQL string, pass them as parameters instead.
"""
import json
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

from flask import current_app, g

sqlite3.register_adapter(Decimal, str)

BOOL_COLUMNS = {"in_stock", "is_visible", "is_unanswered"}


def utcnow():
    return datetime.now(timezone.utc)


class Conn:
    def __init__(self, dialect, raw):
        self.dialect = dialect
        self.raw = raw

    # --- helpers -----------------------------------------------------------------------------
    def _sql(self, sql):
        return sql.replace("?", "%s") if self.dialect == "pg" else sql

    def ts(self, dt):
        """Timestamp parameter in the form this database wants."""
        if self.dialect == "pg":
            return dt
        return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")

    def json_param(self, obj):
        if self.dialect == "pg":
            from psycopg.types.json import Jsonb
            return Jsonb(obj)
        return json.dumps(obj)

    def _norm(self, row):
        out = {}
        for key, val in row.items():
            if val is None:
                out[key] = None
            elif key.endswith("_at") and isinstance(val, str):
                dt = datetime.fromisoformat(val)
                out[key] = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            elif key in BOOL_COLUMNS:
                out[key] = bool(val)
            elif key == "price":
                out[key] = Decimal(str(val))
            elif key == "social_links":
                out[key] = json.loads(val) if isinstance(val, str) else val
            elif key == "session_id":
                out[key] = str(val)
            else:
                out[key] = val
        return out

    # --- API -----------------------------------------------------------------------------------
    def query(self, sql, params=()):
        cur = self.raw.execute(self._sql(sql), tuple(params))
        return [self._norm(dict(r)) for r in cur.fetchall()]

    def one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql, params=()):
        cur = self.raw.execute(self._sql(sql), tuple(params))
        row = cur.fetchone()
        if row is None:
            return None
        return list(dict(row).values())[0]

    def execute(self, sql, params=()):
        cur = self.raw.execute(self._sql(sql), tuple(params))
        return cur.rowcount

    def insert(self, sql, params=()):
        """Run an INSERT and return the new row id."""
        if self.dialect == "pg":
            cur = self.raw.execute(self._sql(sql) + " RETURNING id", tuple(params))
            return dict(cur.fetchone())["id"]
        cur = self.raw.execute(sql, tuple(params))
        return cur.lastrowid

    def run_script(self, script):
        if self.dialect == "pg":
            self.raw.execute(script)  # simple query protocol, several statements, no parameters
        else:
            self.raw.executescript(script)

    def close(self):
        try:
            self.raw.close()
        except Exception:
            pass


def connect(cfg):
    """Open a new connection (autocommit) from the app config."""
    url = cfg.get("DATABASE_URL") or ""
    if url.startswith(("postgresql://", "postgres://")):
        import psycopg
        from psycopg.rows import dict_row
        raw = psycopg.connect(url, autocommit=True, row_factory=dict_row)
        return Conn("pg", raw)
    path = cfg.get("SQLITE_PATH") or "dev.sqlite3"
    raw = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    return Conn("sqlite", raw)


def get_db():
    """Per-request connection, closed automatically when the request ends."""
    if "db" not in g:
        g.db = connect(current_app.config["APP_CFG"])
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()
