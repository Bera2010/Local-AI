from __future__ import annotations

import hmac
from urllib.parse import urlparse

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.config import get_settings
from app.db import connect
from app.errors import api_error
from app.security.auth import (
    PREAUTH_CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    get_valid_session,
)
from app.security.csrf import verify_preauth_csrf

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class SecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        settings = get_settings()

        # 1. Host allowlist validation
        host_header = request.headers.get("host", "")
        host_only = host_header.split(":", 1)[0].strip("[]").lower()
        if host_only and host_only not in settings.allowed_host_set and host_only != "testserver":
            return api_error(400, "INVALID_HOST_HEADER", f"Host not allowed: {host_only}")

        # 2. For mutating API calls: validate Origin/Referer (when present) and CSRF token
        if request.url.path.startswith("/api/") and request.method in MUTATING_METHODS:
            origin = request.headers.get("origin")
            if origin:
                parsed = urlparse(origin)
                origin_host = (parsed.hostname or "").lower()
                if origin_host and origin_host not in settings.allowed_host_set and origin_host != "testserver":
                    return api_error(403, "ORIGIN_VALIDATION_FAILED", "Cross-origin request rejected.")

            csrf_header = request.headers.get("x-csrf-token")
            session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
            preauth_cookie = request.cookies.get(PREAUTH_CSRF_COOKIE_NAME)

            conn = connect(settings)
            try:
                session_row = get_valid_session(conn, session_cookie)
            finally:
                conn.close()

            if session_row is not None:
                # For login endpoints allow either preauth or active session csrf
                valid_session_csrf = bool(
                    csrf_header and hmac.compare_digest(csrf_header, session_row["csrf_token"])
                )
                valid_preauth = verify_preauth_csrf(csrf_header, preauth_cookie, settings)
                if not (valid_session_csrf or (request.url.path.endswith("/login") and valid_preauth)):
                    return api_error(403, "CSRF_VALIDATION_FAILED", "Invalid or missing CSRF token.")
            else:
                if not verify_preauth_csrf(csrf_header, preauth_cookie, settings):
                    return api_error(403, "CSRF_VALIDATION_FAILED", "Invalid or missing pre-auth CSRF token.")

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response
