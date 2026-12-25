from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import connect, log_audit
from app.errors import api_error
from app.security.auth import (
    PREAUTH_CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    consume_invite,
    create_session,
    get_valid_session,
    is_auth_configured,
    is_stepup_active,
    revoke_session,
    verify_role_secret,
)
from app.security.csrf import make_preauth_csrf
from app.security.deps import AuthContext, require_session
from app.security.rate_limit import check_rate_limit, clear_failures, record_failure

router = APIRouter(prefix="/api/auth", tags=["auth"])


class UserLoginRequest(BaseModel):
    passcode: str | None = Field(default=None, max_length=200)
    invite_code: str | None = Field(default=None, max_length=200)


class AdminLoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)


def _set_cookie(response: Response, name: str, value: str, httponly: bool, max_age: int) -> None:
    settings = get_settings()
    response.set_cookie(
        key=name,
        value=value,
        httponly=httponly,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=max_age,
        path="/",
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/csrf")
def get_csrf(request: Request, response: Response):
    settings = get_settings()
    raw_session = request.cookies.get(SESSION_COOKIE_NAME)
    conn = connect(settings)
    try:
        auth_ok = is_auth_configured(conn)
        session = get_valid_session(conn, raw_session)
        if session is not None:
            return {
                "authenticated": True,
                "role": session["role"],
                "session_id": session["id"],
                "csrf_token": session["csrf_token"],
                "stepup_active": is_stepup_active(session),
                "auth_configured": auth_ok,
            }
    finally:
        conn.close()

    if raw_session:
        response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    preauth = make_preauth_csrf(settings)
    _set_cookie(response, PREAUTH_CSRF_COOKIE_NAME, preauth, httponly=True, max_age=3600)
    return {
        "authenticated": False,
        "role": None,
        "session_id": None,
        "csrf_token": preauth,
        "stepup_active": False,
        "auth_configured": auth_ok,
    }


@router.post("/login")
def user_login(payload: UserLoginRequest, request: Request, response: Response):
    settings = get_settings()
    ip = _client_ip(request)
    conn = connect(settings)
    try:
        if not is_auth_configured(conn):
            return api_error(503, "AUTH_NOT_CONFIGURED", "Run `python -m app.cli set-credentials` first.")

        wait = check_rate_limit(conn, ip)
        if wait:
            return api_error(429, "RATE_LIMITED", f"Too many attempts. Retry in {wait}s.")

        invite_id = None
        ok = False
        if payload.invite_code:
            inv = consume_invite(conn, payload.invite_code)
            if inv is not None:
                ok = True
                invite_id = inv["id"]
        elif payload.passcode:
            ok = verify_role_secret(conn, "user", payload.passcode)

        if not ok:
            record_failure(conn, ip)
            return api_error(401, "INVALID_CREDENTIALS", "Invalid passcode or invite code.")

        clear_failures(conn, ip)
        old_token = request.cookies.get(SESSION_COOKIE_NAME)
        old_session = get_valid_session(conn, old_token)
        if old_session:
            revoke_session(conn, old_session["id"])

        raw_token, session = create_session(conn, role="user", invite_id=invite_id, settings=settings)
        log_audit(conn, "user", "login", session["id"], "invite" if invite_id else "passcode")
        _set_cookie(
            response,
            SESSION_COOKIE_NAME,
            raw_token,
            httponly=True,
            max_age=settings.session_ttl_hours * 3600,
        )
        return {
            "authenticated": True,
            "role": "user",
            "session_id": session["id"],
            "csrf_token": session["csrf_token"],
            "stepup_active": False,
        }
    finally:
        conn.close()


@router.post("/admin/login")
def admin_login(payload: AdminLoginRequest, request: Request, response: Response):
    settings = get_settings()
    ip = _client_ip(request)
    conn = connect(settings)
    try:
        if not is_auth_configured(conn):
            return api_error(503, "AUTH_NOT_CONFIGURED", "Run `python -m app.cli set-credentials` first.")

        wait = check_rate_limit(conn, ip)
        if wait:
            return api_error(429, "RATE_LIMITED", f"Too many attempts. Retry in {wait}s.")

        if not verify_role_secret(conn, "admin", payload.password):
            record_failure(conn, ip)
            return api_error(401, "INVALID_CREDENTIALS", "Invalid admin password.")

        clear_failures(conn, ip)
        old_token = request.cookies.get(SESSION_COOKIE_NAME)
        old_session = get_valid_session(conn, old_token)
        if old_session:
            revoke_session(conn, old_session["id"])

        raw_token, session = create_session(conn, role="admin", settings=settings)
        log_audit(conn, "admin", "admin_login", session["id"])
        _set_cookie(
            response,
            SESSION_COOKIE_NAME,
            raw_token,
            httponly=True,
            max_age=settings.session_ttl_hours * 3600,
        )
        return {
            "authenticated": True,
            "role": "admin",
            "session_id": session["id"],
            "csrf_token": session["csrf_token"],
            "stepup_active": False,
        }
    finally:
        conn.close()


@router.post("/logout")
def logout(response: Response, ctx: AuthContext = Depends(require_session)):
    settings = get_settings()
    conn = connect(settings)
    try:
        revoke_session(conn, ctx.session_id)
        log_audit(conn, ctx.role, "logout", ctx.session_id)
    finally:
        conn.close()

    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    preauth = make_preauth_csrf(settings)
    _set_cookie(response, PREAUTH_CSRF_COOKIE_NAME, preauth, httponly=True, max_age=3600)
    return {"ok": True, "csrf_token": preauth}
