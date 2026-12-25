from __future__ import annotations

import hashlib
import hmac
import secrets

from app.config import Settings, get_settings


def make_preauth_csrf(settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    nonce = secrets.token_urlsafe(18)
    sig = hmac.new(
        cfg.csrf_secret.encode("utf-8"),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    return f"{nonce}.{sig}"


def verify_preauth_csrf(token: str | None, cookie_token: str | None, settings: Settings | None = None) -> bool:
    if not token or not cookie_token:
        return False
    if not hmac.compare_digest(token, cookie_token):
        return False
    if "." not in token:
        return False
    nonce, sig = token.split(".", 1)
    cfg = settings or get_settings()
    expected = hmac.new(
        cfg.csrf_secret.encode("utf-8"),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    return hmac.compare_digest(sig, expected)
