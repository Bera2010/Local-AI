from __future__ import annotations

import os
import time
from pathlib import Path

from app.config import Settings, get_settings
from app.db import connect, init_db, utcnow_iso
from app.media_pipeline import write_thumbnail
from app.worker.backends.base import InferenceBackend, JobCancelledError, JobRequest
from app.worker.backends.chat_backend import StrataChatBackend
from app.worker.backends.comfyui_backend import ComfyUIBackend
from app.worker.backends.mock_backend import MockInferenceBackend


def build_backend(settings: Settings) -> InferenceBackend:
    if settings.inference_backend == "comfyui":
        return ComfyUIBackend(settings)
    return MockInferenceBackend()


def _heartbeat(conn) -> None:
    conn.execute(
        "UPDATE system_state SET worker_heartbeat_at = ?, worker_pid = ?, updated_at = ? WHERE id = 1",
        (utcnow_iso(), os.getpid(), utcnow_iso()),
    )


def _claim_next_job(conn):
    conn.execute("BEGIN IMMEDIATE;")
    try:
        state = conn.execute("SELECT * FROM system_state WHERE id = 1").fetchone()
        if state and (state["queue_paused"] or state["gaming_mode_enabled"]):
            conn.execute("ROLLBACK;")
            return None
        row = conn.execute(
            "SELECT * FROM jobs WHERE status = 'QUEUED' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if not row:
            conn.execute("ROLLBACK;")
            return None
        now = utcnow_iso()
        if state and state["gpu_mode"] != "IMAGE":
            conn.execute(
                "UPDATE system_state SET gpu_mode = 'IMAGE', updated_at = ? WHERE id = 1",
                (now,),
            )
        conn.execute(
            "UPDATE jobs SET status = 'RUNNING', progress_pct = 1, started_at = ?, updated_at = ? WHERE id = ?",
            (now, now, row["id"]),
        )
        conn.execute("COMMIT;")
        return conn.execute("SELECT * FROM jobs WHERE id = ?", (row["id"],)).fetchone()
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def run_once(settings: Settings | None = None, backend: InferenceBackend | None = None) -> bool:
    """Process at most one queued job. Returns True if a job was processed."""
    cfg = settings or get_settings()
    be = backend or build_backend(cfg)
    conn = connect(cfg)
    try:
        _heartbeat(conn)
        state = conn.execute("SELECT * FROM system_state WHERE id = 1").fetchone()
        if state and state["gaming_mode_enabled"] and not state["gaming_vram_freed"]:
            be.free_vram()
            if cfg.enable_chat_phase15:
                StrataChatBackend(cfg).unload()
            conn.execute(
                "UPDATE system_state SET gaming_vram_freed = 1, updated_at = ? WHERE id = 1",
                (utcnow_iso(),),
            )

        prev_mode = state["gpu_mode"] if state else "IMAGE"
        job_row = _claim_next_job(conn)
        if job_row is None:
            return False

        # Release Strata RAM+VRAM before ComfyUI starts image generation
        if cfg.enable_chat_phase15 and (prev_mode == "CHAT" or StrataChatBackend(cfg).is_loaded()):
            StrataChatBackend(cfg).unload()

        job_id = job_row["id"]
        output_path = cfg.outputs_dir / f"{job_id}.png"
        thumb_path = cfg.thumbs_dir / f"{job_id}.webp"

        def on_progress(pct: int) -> None:
            conn.execute(
                "UPDATE jobs SET progress_pct = ?, updated_at = ? WHERE id = ? AND status = 'RUNNING'",
                (pct, utcnow_iso(), job_id),
            )

        def is_cancelled() -> bool:
            r = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return r is None or r["status"] in ("CANCELLING", "CANCELLED", "DELETED")

        def on_prompt_id(pid: str) -> None:
            conn.execute(
                "UPDATE jobs SET comfy_prompt_id = ?, updated_at = ? WHERE id = ?",
                (pid, utcnow_iso(), job_id),
            )

        req = JobRequest(
            job_id=job_id,
            task_type=job_row["task_type"],
            model_id=job_row["model_id"],
            prompt=job_row["prompt"],
            negative_prompt=job_row["negative_prompt"],
            width=int(job_row["width"]),
            height=int(job_row["height"]),
            steps=int(job_row["steps"]),
            cfg=float(job_row["cfg"]),
            seed=int(job_row["seed"]),
            input_path=Path(job_row["input_path"]) if job_row["input_path"] else None,
        )

        try:
            be.generate(req, output_path, on_progress, is_cancelled, on_prompt_id)
            write_thumbnail(output_path, thumb_path)
            now = utcnow_iso()
            conn.execute(
                """
                UPDATE jobs
                SET status = 'SUCCEEDED', progress_pct = 100, output_path = ?, thumb_path = ?,
                    finished_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (str(output_path), str(thumb_path), now, now, job_id),
            )
        except JobCancelledError:
            output_path.unlink(missing_ok=True)
            thumb_path.unlink(missing_ok=True)
            now = utcnow_iso()
            conn.execute(
                "UPDATE jobs SET status = 'CANCELLED', finished_at = ?, updated_at = ? WHERE id = ?",
                (now, now, job_id),
            )
        except Exception as exc:
            output_path.unlink(missing_ok=True)
            thumb_path.unlink(missing_ok=True)
            now = utcnow_iso()
            conn.execute(
                "UPDATE jobs SET status = 'FAILED', error_message = ?, finished_at = ?, updated_at = ? WHERE id = ?",
                (str(exc)[:500], now, now, job_id),
            )
        return True
    finally:
        conn.close()


def run_forever() -> None:
    settings = get_settings()
    settings.ensure_dirs()
    init_db(settings)
    backend = build_backend(settings)
    print(f"[worker] started (backend={settings.inference_backend}, pid={os.getpid()})")
    try:
        while True:
            conn = connect(settings)
            try:
                state = conn.execute("SELECT shutdown_requested FROM system_state WHERE id = 1").fetchone()
                if state and state["shutdown_requested"]:
                    backend.interrupt()
                    backend.free_vram()
                    print("[worker] shutdown requested, exiting.")
                    break
            finally:
                conn.close()

            worked = run_once(settings, backend)
            if not worked:
                time.sleep(settings.worker_poll_interval_sec)
    except KeyboardInterrupt:
        backend.interrupt()
        print("[worker] stopped by user.")
