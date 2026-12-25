from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from fastapi import HTTPException, Request

from app.db import connect
from app.security.auth import SESSION_COOKIE_NAME, get_valid_session, is_stepup_active


@dataclass
class AuthContext:
    session_id: str
    role: str
    owner_key: str
    csrf_token: str
    stepup_active: bool


def get_optional_auth(request: Request) -> AuthContext | None:
    raw = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw:
        return None
    conn = connect()
    try:
        row = get_valid_session(conn, raw)
        if not row:
            return None
        owner_key = row["owner_key"] if "owner_key" in row.keys() and row["owner_key"] else f"session:{row['id']}"
        return AuthContext(
            session_id=row["id"],
            role=row["role"],
            owner_key=owner_key,
            csrf_token=row["csrf_token"],
            stepup_active=is_stepup_active(row),
        )
    finally:
        conn.close()


def require_session(request: Request) -> AuthContext:
    ctx = get_optional_auth(request)
    if ctx is None:
        raise HTTPException(
            status_code=401,
            detail={"code": "AUTH_REQUIRED", "message": "Authentication required."},
        )
    return ctx


def require_admin(request: Request) -> AuthContext:
    ctx = require_session(request)
    if ctx.role != "admin":
        raise HTTPException(
            status_code=403,
            detail={"code": "ADMIN_REQUIRED", "message": "Admin role required."},
        )
    return ctx


def require_admin_stepup(request: Request) -> AuthContext:
    ctx = require_admin(request)
    if not ctx.stepup_active:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ADMIN_STEPUP_REQUIRED",
                "message": "Please re-enter admin password to perform this action.",
            },
        )
    return ctx
