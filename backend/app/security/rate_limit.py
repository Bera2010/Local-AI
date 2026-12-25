from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

MAX_FAILS = 5
LOCKOUT_SECONDS = 60


def check_rate_limit(conn: sqlite3.Connection, ip: str) -> int | None:
    if ip in ("127.0.0.1", "::1"):
        return None
    row = conn.execute(
        "SELECT fail_count, locked_until FROM login_attempts WHERE ip = ?",
        (ip,),
    ).fetchone()
    if not row or not row["locked_until"]:
        return None
    try:
        until = datetime.fromisoformat(row["locked_until"])
    except ValueError:
        return None
    remaining = int((until - datetime.now(timezone.utc)).total_seconds())
    return remaining if remaining > 0 else None


def record_failure(conn: sqlite3.Connection, ip: str) -> None:
    if ip in ("127.0.0.1", "::1"):
        return
    now = datetime.now(timezone.utc)
    row = conn.execute(
        "SELECT fail_count FROM login_attempts WHERE ip = ?",
        (ip,),
    ).fetchone()
    count = (row["fail_count"] if row else 0) + 1
    locked_until = None
    if count >= MAX_FAILS:
        locked_until = (now + timedelta(seconds=LOCKOUT_SECONDS)).isoformat()
    conn.execute(
        """
        INSERT INTO login_attempts (ip, fail_count, locked_until, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(ip) DO UPDATE SET
            fail_count = excluded.fail_count,
            locked_until = excluded.locked_until,
            updated_at = excluded.updated_at
        """,
        (ip, count, locked_until, now.isoformat()),
    )


def clear_failures(conn: sqlite3.Connection, ip: str) -> None:
    conn.execute("DELETE FROM login_attempts WHERE ip = ?", (ip,))
