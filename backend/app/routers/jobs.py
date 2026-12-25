from __future__ import annotations

import random
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import connect, log_audit, utcnow_iso
from app.errors import api_error
from app.media_pipeline import UploadValidationError, sanitize_image_bytes
from app.safety import check_prompt_safety
from app.security.deps import AuthContext, require_session
from app.telemetry import get_disk_stats

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

VISIBLE_STATUSES = ("QUEUED", "RUNNING", "CANCELLING", "SUCCEEDED", "FAILED", "CANCELLED")


class JobCreateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    negative_prompt: str = Field(default="", max_length=1000)
    model_id: str | None = None
    width: int = Field(default=1024, ge=256, le=2048)
    height: int = Field(default=1024, ge=256, le=2048)
    steps: int | None = Field(default=None, ge=1, le=50)
    cfg: float | None = Field(default=None, ge=0.0, le=20.0)
    seed: int | None = Field(default=None, ge=-1, le=2_147_483_647)


class ReportRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def _serialize_job(row, queue_position: int | None = None) -> dict:
    has_output = bool(row["output_path"] and Path(row["output_path"]).exists())
    has_thumb = bool(row["thumb_path"] and Path(row["thumb_path"]).exists())
    has_input = bool(row["input_path"] and Path(row["input_path"]).exists())
    return {
        "id": row["id"],
        "task_type": row["task_type"],
        "model_id": row["model_id"],
        "status": row["status"],
        "prompt": row["prompt"],
        "negative_prompt": row["negative_prompt"],
        "width": row["width"],
        "height": row["height"],
        "steps": row["steps"],
        "cfg": row["cfg"],
        "seed": row["seed"],
        "progress_pct": row["progress_pct"],
        "queue_position": queue_position,
        "error_message": row["error_message"],
        "output_url": f"/api/jobs/{row['id']}/output" if has_output else None,
        "thumb_url": f"/api/jobs/{row['id']}/thumb" if has_thumb else None,
        "input_url": f"/api/jobs/{row['id']}/input" if has_input else None,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    }


def _file_headers(download: bool, filename: str) -> dict[str, str]:
    disp = f'attachment; filename="{filename}"' if download else "inline"
    return {
        "Content-Disposition": disp,
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }


def _resolve_model(conn, requested_id: str | None, task_type: str, backend_mode: str):
    if requested_id:
        row = conn.execute("SELECT * FROM models WHERE id = ?", (requested_id,)).fetchone()
        return row
    if backend_mode == "mock" and task_type == "txt2img":
        row = conn.execute("SELECT * FROM models WHERE id = 'mock_preview_t2i'").fetchone()
        if row:
            return row
    return conn.execute(
        "SELECT * FROM models WHERE task_type = ? AND enabled = 1 ORDER BY id LIMIT 1",
        (task_type,),
    ).fetchone()


@router.post("")
def create_job(payload: JobCreateRequest, ctx: AuthContext = Depends(require_session)):
    settings = get_settings()

    safe, reason = check_prompt_safety(payload.prompt)
    if not safe:
        return api_error(422, "SAFETY_POLICY_VIOLATION", reason or "Prompt rejected.")

    disk = get_disk_stats(settings.data_dir)
    if disk["free_gib"] < settings.min_free_disk_gb:
        return api_error(507, "DISK_WATERMARK_HARD_STOP", f"Insufficient free disk: {disk['free_gib']} GiB.")

    conn = connect(settings)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        state = conn.execute("SELECT * FROM system_state WHERE id = 1").fetchone()
        if state and (state["queue_paused"] or state["gaming_mode_enabled"]):
            conn.execute("ROLLBACK;")
            why = "Gaming mode is enabled." if state["gaming_mode_enabled"] else (state["pause_reason"] or "Queue is paused.")
            return api_error(409, "QUEUE_PAUSED", why)

        active_count = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('QUEUED', 'RUNNING', 'CANCELLING')"
        ).fetchone()[0]
        if active_count >= settings.max_queue_depth:
            conn.execute("ROLLBACK;")
            return api_error(429, "QUEUE_FULL", f"Queue is full ({settings.max_queue_depth} jobs).")

        since_24h = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        daily_used = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE session_id = ? AND created_at >= ?",
            (ctx.session_id, since_24h),
        ).fetchone()[0]
        if daily_used >= settings.daily_job_quota and ctx.role != "admin":
            conn.execute("ROLLBACK;")
            return api_error(429, "DAILY_QUOTA_EXCEEDED", "Daily quota exceeded for this session.")

        model = _resolve_model(conn, payload.model_id, "txt2img", settings.inference_backend)
        if not model or not model["enabled"]:
            conn.execute("ROLLBACK;")
            return api_error(422, "VALIDATION_ERROR", "Selected model is unavailable or disabled.")

        job_id = secrets.token_hex(8)
        now = utcnow_iso()
        expires_at = (datetime.now(timezone.utc) + timedelta(hours=settings.retention_hours)).isoformat()
        seed = payload.seed if (payload.seed is not None and payload.seed >= 0) else random.randint(0, 2_147_483_647)
        steps = payload.steps if payload.steps is not None else int(model["default_steps"])
        cfg = payload.cfg if payload.cfg is not None else float(model["default_cfg"])

        conn.execute(
            """
            INSERT INTO jobs (
                id, session_id, task_type, model_id, status, prompt, negative_prompt,
                width, height, steps, cfg, seed, progress_pct, created_at, updated_at, expires_at
            ) VALUES (?, ?, 'txt2img', ?, 'QUEUED', ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (
                job_id,
                ctx.session_id,
                model["id"],
                payload.prompt.strip(),
                payload.negative_prompt.strip(),
                payload.width,
                payload.height,
                steps,
                cfg,
                seed,
                now,
                now,
                expires_at,
            ),
        )
        conn.execute("COMMIT;")
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        pos = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = 'QUEUED' AND created_at <= ?",
            (row["created_at"],),
        ).fetchone()[0]
    except Exception:
        conn.execute("ROLLBACK;")
        raise
    finally:
        conn.close()

    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=201, content=_serialize_job(row, queue_position=pos))


@router.post("/validate-upload")
async def validate_upload(
    file: UploadFile = File(...),
    _ctx: AuthContext = Depends(require_session),
):
    settings = get_settings()
    raw = await file.read()
    try:
        _sanitized, meta = sanitize_image_bytes(raw, settings.max_upload_mb * 1024 * 1024)
    except UploadValidationError as exc:
        return api_error(exc.status_code, exc.code, exc.message)
    return {"ok": True, "meta": meta}


@router.post("/edit")
async def create_edit_job(
    prompt: str = Form(...),
    negative_prompt: str = Form(""),
    steps: int = Form(8),
    cfg: float = Form(1.0),
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_session),
):
    settings = get_settings()
    if not settings.enable_phase2_edit:
        return api_error(403, "FEATURE_DISABLED", "Phase 2 image edit is currently disabled.")

    safe, reason = check_prompt_safety(prompt)
    if not safe:
        return api_error(422, "SAFETY_POLICY_VIOLATION", reason or "Prompt rejected.")

    raw = await file.read()
    try:
        sanitized, meta = sanitize_image_bytes(raw, settings.max_upload_mb * 1024 * 1024)
    except UploadValidationError as exc:
        return api_error(exc.status_code, exc.code, exc.message)

    job_id = secrets.token_hex(8)
    input_path = settings.inputs_dir / f"{job_id}.png"
    input_path.parent.mkdir(parents=True, exist_ok=True)
    input_path.write_bytes(sanitized)

    now = utcnow_iso()
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=settings.retention_hours)).isoformat()
    seed = random.randint(0, 2_147_483_647)

    conn = connect(settings)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        model = conn.execute("SELECT * FROM models WHERE id = 'qwen_image_2_1_turbo_edit'").fetchone()
        if not model:
            conn.execute("ROLLBACK;")
            input_path.unlink(missing_ok=True)
            return api_error(422, "VALIDATION_ERROR", "Edit model not configured.")
        conn.execute(
            """
            INSERT INTO jobs (
                id, session_id, task_type, model_id, status, prompt, negative_prompt,
                width, height, steps, cfg, seed, progress_pct, input_path, created_at, updated_at, expires_at
            ) VALUES (?, ?, 'img2img', ?, 'QUEUED', ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                job_id,
                ctx.session_id,
                model["id"],
                prompt.strip(),
                negative_prompt.strip(),
                int(meta["width"]),
                int(meta["height"]),
                max(1, min(50, steps)),
                max(0.0, min(20.0, cfg)),
                seed,
                str(input_path),
                now,
                now,
                expires_at,
            ),
        )
        conn.execute("COMMIT;")
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    except Exception:
        conn.execute("ROLLBACK;")
        input_path.unlink(missing_ok=True)
        raise
    finally:
        conn.close()

    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=201, content=_serialize_job(row))


@router.get("")
def list_jobs(limit: int = 30, ctx: AuthContext = Depends(require_session)):
    limit = max(1, min(100, limit))
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT * FROM jobs
            WHERE session_id = ? AND status IN ('QUEUED','RUNNING','CANCELLING','SUCCEEDED','FAILED','CANCELLED')
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (ctx.session_id, limit),
        ).fetchall()
    finally:
        conn.close()
    return {"jobs": [_serialize_job(r) for r in rows]}


def _load_owned_job(conn, job_id: str, ctx: AuthContext):
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return None
    if row["session_id"] != ctx.session_id and ctx.role != "admin":
        return None
    if row["status"] not in VISIBLE_STATUSES and ctx.role != "admin":
        return None
    return row


@router.get("/{job_id}")
def get_job(job_id: str, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        row = _load_owned_job(conn, job_id, ctx)
        if not row:
            return api_error(404, "JOB_NOT_FOUND", "Job not found.")
        pos = None
        if row["status"] == "QUEUED":
            pos = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status = 'QUEUED' AND created_at <= ?",
                (row["created_at"],),
            ).fetchone()[0]
    finally:
        conn.close()
    return _serialize_job(row, queue_position=pos)


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        row = _load_owned_job(conn, job_id, ctx)
        if not row:
            return api_error(404, "JOB_NOT_FOUND", "Job not found.")
        now = utcnow_iso()
        if row["status"] == "QUEUED":
            conn.execute(
                "UPDATE jobs SET status = 'CANCELLED', finished_at = ?, updated_at = ? WHERE id = ?",
                (now, now, job_id),
            )
            updated = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return _serialize_job(updated)
        if row["status"] == "RUNNING":
            conn.execute(
                "UPDATE jobs SET status = 'CANCELLING', updated_at = ? WHERE id = ?",
                (now, job_id),
            )
            updated = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=202, content=_serialize_job(updated))
        return api_error(409, "JOB_NOT_CANCELLABLE", f"Job in status '{row['status']}' cannot be cancelled.")
    finally:
        conn.close()


def _unlink_job_files(row) -> None:
    for col in ("output_path", "thumb_path", "input_path"):
        p = row[col]
        if p:
            try:
                Path(p).unlink(missing_ok=True)
            except OSError:
                pass


@router.delete("/{job_id}")
def delete_job(job_id: str, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        row = _load_owned_job(conn, job_id, ctx)
        if not row:
            return api_error(404, "JOB_NOT_FOUND", "Job not found.")
        if row["status"] in ("RUNNING", "CANCELLING"):
            return api_error(409, "JOB_NOT_CANCELLABLE", "Cancel the running job before deleting it.")
        _unlink_job_files(row)
        now = utcnow_iso()
        conn.execute(
            """
            UPDATE jobs
            SET status = 'DELETED', prompt = '[deleted]', negative_prompt = '',
                output_path = NULL, thumb_path = NULL, input_path = NULL, updated_at = ?
            WHERE id = ?
            """,
            (now, job_id),
        )
        log_audit(conn, ctx.role, "delete_job", job_id)
    finally:
        conn.close()
    return {"ok": True, "id": job_id}


@router.post("/{job_id}/report")
def report_job(job_id: str, payload: ReportRequest, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        row = _load_owned_job(conn, job_id, ctx)
        if not row:
            return api_error(404, "JOB_NOT_FOUND", "Job not found.")
        report_id = secrets.token_hex(8)
        now = utcnow_iso()
        conn.execute(
            "INSERT INTO content_reports (id, job_id, session_id, reason, resolution, created_at) VALUES (?, ?, ?, ?, 'OPEN', ?)",
            (report_id, job_id, ctx.session_id, payload.reason.strip(), now),
        )
        conn.execute("UPDATE jobs SET status = 'QUARANTINED', updated_at = ? WHERE id = ?", (now, job_id))
        log_audit(conn, ctx.role, "report_job", job_id, report_id)
    finally:
        conn.close()
    return {"ok": True, "report_id": report_id}


@router.get("/{job_id}/output")
def download_output(job_id: str, download: int = 0, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        row = _load_owned_job(conn, job_id, ctx)
    finally:
        conn.close()
    if not row or not row["output_path"]:
        return api_error(404, "JOB_NOT_FOUND", "Output not found.")
    path = Path(row["output_path"])
    if not path.exists():
        return api_error(404, "JOB_NOT_FOUND", "Output file missing.")
    return FileResponse(path, media_type="image/png", headers=_file_headers(bool(download), f"{job_id}.png"))


@router.get("/{job_id}/thumb")
def download_thumb(job_id: str, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        row = _load_owned_job(conn, job_id, ctx)
    finally:
        conn.close()
    if not row or not row["thumb_path"]:
        return api_error(404, "JOB_NOT_FOUND", "Thumbnail not found.")
    path = Path(row["thumb_path"])
    if not path.exists():
        return api_error(404, "JOB_NOT_FOUND", "Thumbnail file missing.")
    return FileResponse(path, media_type="image/webp", headers=_file_headers(False, f"{job_id}.webp"))
