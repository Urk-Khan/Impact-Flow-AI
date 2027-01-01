"""Password protection for the championship app."""
from __future__ import annotations

import hashlib
import hmac
import time
from typing import Optional

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

from backend.org.config import settings

COOKIE = "impactflow_session"
PUBLIC_PATHS = {
    "/login",
    "/api/auth/login",
    "/api/health",
    "/login.css",
}


def _sign(payload: str) -> str:
    return hmac.new(settings.session_secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def make_session() -> str:
    expiry = str(int(time.time()) + 60 * 60 * 24 * 14)
    return f"{expiry}.{_sign(expiry)}"


def valid_session(token: Optional[str]) -> bool:
    if not token or "." not in token:
        return False
    expiry, sig = token.split(".", 1)
    if not hmac.compare_digest(sig, _sign(expiry)):
        return False
    try:
        return int(expiry) >= int(time.time())
    except ValueError:
        return False


def password_ok(password: str) -> bool:
    expected = settings.app_password
    if not expected:
        return True
    return hmac.compare_digest(password.encode("utf-8"), expected.encode("utf-8"))


def is_public(path: str) -> bool:
    if path in PUBLIC_PATHS:
        return True
    if path.startswith("/login"):
        return True
    return False


async def auth_middleware(request: Request, call_next):
    if not settings.auth_enabled or is_public(request.url.path):
        return await call_next(request)
    token = request.cookies.get(COOKIE)
    if valid_session(token):
        return await call_next(request)
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Authentication required"}, status_code=401)
    return RedirectResponse(url="/login", status_code=302)
