from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends

from app.config import get_settings
from app.db import connect
from app.security.deps import AuthContext, require_session

router = APIRouter(prefix="/api/queue", tags=["queue"])


@router.get("/status")
def queue_status(ctx: AuthContext = Depends(require_session)):
    settings = get_settings()
    conn = connect(settings)
    try:
        state = conn.execute("SELECT * FROM system_state WHERE id = 1").fetchone()
        queued = conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'QUEUED'").fetchone()[0]
        running = conn.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('RUNNING', 'CANCELLING')").fetchone()[0]
        since_24h = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        daily_used = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE session_id = ? AND created_at >= ?",
            (ctx.session_id, since_24h),
        ).fetchone()[0]
    finally:
        conn.close()

    worker_online = False
    if state and state["worker_heartbeat_at"]:
        try:
            hb = datetime.fromisoformat(state["worker_heartbeat_at"])
            worker_online = (datetime.now(timezone.utc) - hb).total_seconds() < 15
        except ValueError:
            worker_online = False

    return {
        "queued_count": queued,
        "running_count": running,
        "max_queue_depth": settings.max_queue_depth,
        "queue_paused": bool(state["queue_paused"]) if state else False,
        "pause_reason": state["pause_reason"] if state else None,
        "gaming_mode_enabled": bool(state["gaming_mode_enabled"]) if state else False,
        "gpu_mode": state["gpu_mode"] if state else "IMAGE",
        "worker_online": worker_online,
        "daily_quota_used": daily_used,
        "daily_quota_limit": settings.daily_job_quota,
    }
