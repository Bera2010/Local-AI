from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import backup_db, connect, log_audit, utcnow_iso
from app.errors import api_error
from app.security.auth import activate_stepup, create_invite, verify_role_secret
from app.security.deps import AuthContext, require_admin, require_admin_stepup
from app.telemetry import collect_telemetry

router = APIRouter(prefix="/api/admin", tags=["admin"])


class StepUpRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class ToggleRequest(BaseModel):
    enabled: bool


class InviteCreateRequest(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    max_uses: int = Field(default=1, ge=1, le=50)
    expires_hours: int | None = Field(default=72, ge=1, le=720)


@router.post("/step-up")
def step_up(payload: StepUpRequest, ctx: AuthContext = Depends(require_admin)):
    conn = connect()
    try:
        if not verify_role_secret(conn, "admin", payload.password):
            return api_error(401, "INVALID_CREDENTIALS", "Invalid admin password.")
        until = activate_stepup(conn, ctx.session_id)
        log_audit(conn, "admin", "step_up", ctx.session_id)
    finally:
        conn.close()
    return {"ok": True, "admin_stepup_until": until}


@router.get("/overview")
def overview(_ctx: AuthContext = Depends(require_admin)):
    settings = get_settings()
    conn = connect(settings)
    try:
        state = conn.execute("SELECT * FROM system_state WHERE id = 1").fetchone()
        counts = dict(
            conn.execute(
                "SELECT status, COUNT(*) FROM jobs GROUP BY status"
            ).fetchall()
        )
        audits = [
            dict(r)
            for r in conn.execute(
                "SELECT actor_role, action, target_id, detail, created_at FROM audit_events ORDER BY id DESC LIMIT 20"
            ).fetchall()
        ]
        models = [dict(r) for r in conn.execute("SELECT id, display_name, task_type, backend, enabled FROM models").fetchall()]
        active_sessions = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE revoked_at IS NULL AND expires_at > ?",
            (utcnow_iso(),),
        ).fetchone()[0]
    finally:
        conn.close()

    worker_online = False
    if state and state["worker_heartbeat_at"]:
        try:
            hb = datetime.fromisoformat(state["worker_heartbeat_at"])
            worker_online = (datetime.now(timezone.utc) - hb).total_seconds() < 15
        except ValueError:
            pass

    return {
        "telemetry": collect_telemetry(settings),
        "system_state": {
            "queue_paused": bool(state["queue_paused"]) if state else False,
            "pause_reason": state["pause_reason"] if state else None,
            "gaming_mode_enabled": bool(state["gaming_mode_enabled"]) if state else False,
            "gpu_mode": state["gpu_mode"] if state else "IMAGE",
            "worker_online": worker_online,
            "worker_heartbeat_at": state["worker_heartbeat_at"] if state else None,
        },
        "job_counts": counts,
        "active_sessions": active_sessions,
        "models": models,
        "audit_events": audits,
    }


@router.post("/queue/pause")
def pause_queue(ctx: AuthContext = Depends(require_admin)):
    conn = connect()
    try:
        conn.execute(
            "UPDATE system_state SET queue_paused = 1, pause_reason = 'ADMIN_PAUSED', updated_at = ? WHERE id = 1",
            (utcnow_iso(),),
        )
        log_audit(conn, ctx.role, "queue_pause")
    finally:
        conn.close()
    return {"ok": True, "queue_paused": True}


@router.post("/queue/resume")
def resume_queue(ctx: AuthContext = Depends(require_admin)):
    conn = connect()
    try:
        conn.execute(
            "UPDATE system_state SET queue_paused = 0, pause_reason = NULL, updated_at = ? WHERE id = 1",
            (utcnow_iso(),),
        )
        log_audit(conn, ctx.role, "queue_resume")
    finally:
        conn.close()
    return {"ok": True, "queue_paused": False}


@router.post("/gaming-mode")
def toggle_gaming_mode(payload: ToggleRequest, ctx: AuthContext = Depends(require_admin)):
    conn = connect()
    try:
        conn.execute(
            "UPDATE system_state SET gaming_mode_enabled = ?, gaming_vram_freed = 0, updated_at = ? WHERE id = 1",
            (1 if payload.enabled else 0, utcnow_iso()),
        )
        log_audit(conn, ctx.role, "gaming_mode", detail=str(payload.enabled))
    finally:
        conn.close()
    return {"ok": True, "gaming_mode_enabled": payload.enabled}


@router.patch("/models/{model_id}")
def toggle_model(model_id: str, payload: ToggleRequest, ctx: AuthContext = Depends(require_admin)):
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM models WHERE id = ?", (model_id,)).fetchone()
        if not row:
            return api_error(404, "VALIDATION_ERROR", "Model not found.")
        conn.execute("UPDATE models SET enabled = ? WHERE id = ?", (1 if payload.enabled else 0, model_id))
        log_audit(conn, ctx.role, "toggle_model", model_id, str(payload.enabled))
    finally:
        conn.close()
    return {"ok": True, "id": model_id, "enabled": payload.enabled}


@router.get("/invites")
def list_invites(_ctx: AuthContext = Depends(require_admin)):
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id, label, code_prefix, max_uses, uses_count, expires_at, revoked, created_at FROM invites ORDER BY created_at DESC"
        ).fetchall()
    finally:
        conn.close()
    return {"invites": [dict(r) for r in rows]}


@router.post("/invites")
def create_invite_endpoint(payload: InviteCreateRequest, ctx: AuthContext = Depends(require_admin_stepup)):
    conn = connect()
    try:
        raw_code, row = create_invite(conn, payload.label, payload.max_uses, payload.expires_hours)
        log_audit(conn, ctx.role, "create_invite", row["id"], payload.label)
    finally:
        conn.close()
    return JSONResponse(
        status_code=201,
        content={
            "id": row["id"],
            "label": row["label"],
            "code_prefix": row["code_prefix"],
            "code": raw_code,
            "max_uses": row["max_uses"],
            "expires_at": row["expires_at"],
        },
    )


@router.delete("/invites/{invite_id}")
def revoke_invite_endpoint(invite_id: str, ctx: AuthContext = Depends(require_admin_stepup)):
    conn = connect()
    try:
        conn.execute("UPDATE invites SET revoked = 1 WHERE id = ?", (invite_id,))
        log_audit(conn, ctx.role, "revoke_invite", invite_id)
    finally:
        conn.close()
    return {"ok": True, "id": invite_id}


@router.post("/sessions/revoke")
def revoke_all_user_sessions(ctx: AuthContext = Depends(require_admin_stepup)):
    conn = connect()
    try:
        now = utcnow_iso()
        cur = conn.execute(
            "UPDATE sessions SET revoked_at = ? WHERE revoked_at IS NULL AND id != ?",
            (now, ctx.session_id),
        )
        log_audit(conn, ctx.role, "revoke_sessions", detail=str(cur.rowcount))
    finally:
        conn.close()
    return {"ok": True, "revoked_count": cur.rowcount}


@router.post("/storage/purge-expired")
def purge_expired(ctx: AuthContext = Depends(require_admin_stepup)):
    conn = connect()
    purged = 0
    try:
        now = utcnow_iso()
        rows = conn.execute(
            "SELECT * FROM jobs WHERE expires_at IS NOT NULL AND expires_at < ? AND status IN ('SUCCEEDED','FAILED','CANCELLED')",
            (now,),
        ).fetchall()
        for r in rows:
            for col in ("output_path", "thumb_path", "input_path"):
                if r[col]:
                    try:
                        Path(r[col]).unlink(missing_ok=True)
                    except OSError:
                        pass
            conn.execute(
                "UPDATE jobs SET status = 'EXPIRED', prompt = '[expired]', output_path = NULL, thumb_path = NULL, updated_at = ? WHERE id = ?",
                (now, r["id"]),
            )
            purged += 1
        log_audit(conn, ctx.role, "purge_expired", detail=str(purged))
    finally:
        conn.close()
    return {"ok": True, "purged_count": purged}


@router.post("/db/backup")
def create_backup(ctx: AuthContext = Depends(require_admin_stepup)):
    filename, size_bytes = backup_db()
    conn = connect()
    try:
        log_audit(conn, ctx.role, "db_backup", filename, str(size_bytes))
    finally:
        conn.close()
    return JSONResponse(status_code=201, content={"filename": filename, "size_bytes": size_bytes})


@router.post("/gpu/unload")
def unload_gpu(ctx: AuthContext = Depends(require_admin)):
    from app.worker.backends.chat_backend import StrataChatBackend
    from app.worker.backends.comfyui_backend import ComfyUIBackend

    settings = get_settings()
    if settings.inference_backend == "comfyui":
        ComfyUIBackend(settings).free_vram()
    if settings.enable_chat_phase15:
        StrataChatBackend(settings).unload()
    conn = connect(settings)
    try:
        log_audit(conn, ctx.role, "gpu_unload")
    finally:
        conn.close()
    return {"ok": True}
