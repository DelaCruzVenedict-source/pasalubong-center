"""Small security helpers: CSRF tokens, in-memory rate limiting, client IP."""
import hmac
import secrets
import threading
import time
from collections import deque

from flask import abort, request, session


def csrf_token():
    """Return the CSRF token for this browser session (created on first use)."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def check_csrf():
    """Abort with 400 unless the request carries the session's CSRF token (form field or header)."""
    expected = session.get("csrf_token", "")
    supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
    if not expected or not supplied or not hmac.compare_digest(expected, supplied):
        abort(400, description="Invalid or missing CSRF token. Reload the page and try again.")


class RateLimiter:
    """Sliding-window limiter kept in memory.

    The app runs as a single gunicorn worker (several threads), so one in-memory limiter is enough.
    If you ever run several workers or containers, move this to Redis.
    """

    def __init__(self):
        self._hits = {}
        self._lock = threading.Lock()

    def allow(self, key, limit, window_seconds):
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                if len(self._hits) > 20000:  # keep memory bounded
                    self._prune(now, window_seconds)
                q = self._hits[key] = deque()
            while q and now - q[0] >= window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False, max(1, int(window_seconds - (now - q[0])) + 1)
            q.append(now)
            return True, 0

    def _prune(self, now, window_seconds):
        for k in [k for k, q in self._hits.items() if not q or now - q[-1] >= window_seconds]:
            self._hits.pop(k, None)

    def reset(self):
        with self._lock:
            self._hits.clear()


def client_ip():
    # When TRUST_PROXY is on, werkzeug's ProxyFix has already put the real IP in remote_addr.
    return request.remote_addr or "unknown"
