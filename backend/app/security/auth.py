from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from app.config import Settings, get_settings
from app.db import utcnow_iso

SESSION_COOKIE_NAME = "studio_session"
PREAUTH_CSRF_COOKIE_NAME = "studio_csrf"
STEPUP_MINUTES = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_secret(plain: str) -> tuple[str, str]:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        plain.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return salt.hex(), digest.hex()


def verify_secret(plain: str, salt_hex: str, hash_hex: str) -> bool:
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except ValueError:
        return False
    computed = hashlib.scrypt(
        plain.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return hmac.compare_digest(computed, expected)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def is_auth_configured(conn: sqlite3.Connection) -> bool:
    rows = conn.execute("SELECT role FROM auth_credentials").fetchall()
    roles = {r["role"] for r in rows}
    return "admin" in roles and ("user" in roles or _has_active_invite(conn))


def _has_active_invite(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM invites WHERE revoked = 0 AND uses_count < max_uses LIMIT 1"
    ).fetchone()
    return row is not None


def set_credential(conn: sqlite3.Connection, role: str, secret: str) -> None:
    if role not in ("user", "admin"):
        raise ValueError("role must be 'user' or 'admin'")
    if len(secret) < 6:
        raise ValueError("secret must be at least 6 characters")
    salt_hex, hash_hex = hash_secret(secret)
    conn.execute(
        """
        INSERT INTO auth_credentials (role, salt_hex, hash_hex, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(role) DO UPDATE SET
            salt_hex = excluded.salt_hex,
            hash_hex = excluded.hash_hex,
            updated_at = excluded.updated_at
        """,
        (role, salt_hex, hash_hex, utcnow_iso()),
    )


def verify_role_secret(conn: sqlite3.Connection, role: str, secret: str) -> bool:
    row = conn.execute(
        "SELECT salt_hex, hash_hex FROM auth_credentials WHERE role = ?",
        (role,),
    ).fetchone()
    if not row:
        return False
    return verify_secret(secret, row["salt_hex"], row["hash_hex"])


def compute_owner_key(role: str, session_id: str, invite_id: str | None) -> str:
    if role == "admin":
        return "admin"
    if invite_id:
        return f"invite:{invite_id}"
    return f"session:{session_id}"


def create_session(
    conn: sqlite3.Connection,
    role: str,
    invite_id: str | None = None,
    settings: Settings | None = None,
) -> tuple[str, sqlite3.Row]:
    cfg = settings or get_settings()
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)
    session_id = secrets.token_hex(12)
    owner_key = compute_owner_key(role, session_id, invite_id)
    csrf_token = secrets.token_urlsafe(24)
    now = _now()
    expires = now + timedelta(hours=cfg.session_ttl_hours)
    conn.execute(
        """
        INSERT INTO sessions (
            id, token_hash, role, owner_key, csrf_token, invite_id,
            created_at, expires_at, last_seen_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            token_hash,
            role,
            owner_key,
            csrf_token,
            invite_id,
            now.isoformat(),
            expires.isoformat(),
            now.isoformat(),
        ),
    )
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return raw_token, row


def get_valid_session(conn: sqlite3.Connection, raw_token: str | None) -> sqlite3.Row | None:
    if not raw_token:
        return None
    token_hash = hash_token(raw_token)
    row = conn.execute(
        "SELECT * FROM sessions WHERE token_hash = ? AND revoked_at IS NULL",
        (token_hash,),
    ).fetchone()
    if not row:
        return None
    try:
        exp = datetime.fromisoformat(row["expires_at"])
    except ValueError:
        return None
    if exp <= _now():
        return None
    conn.execute(
        "UPDATE sessions SET last_seen_at = ? WHERE id = ?",
        (utcnow_iso(), row["id"]),
    )
    return row


def revoke_session(conn: sqlite3.Connection, session_id: str) -> None:
    conn.execute(
        "UPDATE sessions SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
        (utcnow_iso(), session_id),
    )


def activate_stepup(conn: sqlite3.Connection, session_id: str) -> str:
    until = (_now() + timedelta(minutes=STEPUP_MINUTES)).isoformat()
    conn.execute(
        "UPDATE sessions SET admin_stepup_until = ? WHERE id = ?",
        (until, session_id),
    )
    return until


def is_stepup_active(session_row: sqlite3.Row) -> bool:
    raw = session_row["admin_stepup_until"]
    if not raw:
        return False
    try:
        until = datetime.fromisoformat(raw)
    except ValueError:
        return False
    return until > _now()


def consume_invite(conn: sqlite3.Connection, code: str) -> sqlite3.Row | None:
    code_hash = hash_token(code.strip())
    now_iso = utcnow_iso()
    conn.execute("BEGIN IMMEDIATE;")
    try:
        row = conn.execute(
            """
            SELECT * FROM invites
            WHERE code_hash = ? AND revoked = 0 AND uses_count < max_uses
              AND (expires_at IS NULL OR expires_at > ?)
            """,
            (code_hash, now_iso),
        ).fetchone()
        if not row:
            conn.execute("ROLLBACK;")
            return None
        conn.execute(
            "UPDATE invites SET uses_count = uses_count + 1 WHERE id = ?",
            (row["id"],),
        )
        conn.execute("COMMIT;")
        return row
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def create_invite(
    conn: sqlite3.Connection,
    label: str,
    max_uses: int = 1,
    expires_hours: int | None = 72,
) -> tuple[str, sqlite3.Row]:
    raw_code = f"inv-{secrets.token_urlsafe(12)}"
    invite_id = secrets.token_hex(8)
    expires_at = (
        (_now() + timedelta(hours=expires_hours)).isoformat()
        if expires_hours is not None
        else None
    )
    conn.execute(
        """
        INSERT INTO invites (
            id, label, code_prefix, code_hash, max_uses, uses_count,
            expires_at, revoked, created_at
        ) VALUES (?, ?, ?, ?, ?, 0, ?, 0, ?)
        """,
        (
            invite_id,
            label,
            raw_code[:8],
            hash_token(raw_code),
            max_uses,
            expires_at,
            utcnow_iso(),
        ),
    )
    row = conn.execute("SELECT * FROM invites WHERE id = ?", (invite_id,)).fetchone()
    return raw_code, row
