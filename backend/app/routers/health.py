from __future__ import annotations

from fastapi import APIRouter

from app.config import get_settings
from app.db import connect
from app.security.auth import is_auth_configured

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health():
    settings = get_settings()
    conn = connect(settings)
    try:
        auth_ok = is_auth_configured(conn)
        state = conn.execute("SELECT gpu_mode, gaming_mode_enabled, queue_paused FROM system_state WHERE id = 1").fetchone()
    finally:
        conn.close()

    return {
        "status": "ok",
        "runtime_mode": settings.runtime_mode,
        "inference_backend": settings.inference_backend,
        "mock_mode": settings.inference_backend == "mock",
        "auth_configured": auth_ok,
        "gpu_mode": state["gpu_mode"] if state else "IMAGE",
        "gaming_mode": bool(state["gaming_mode_enabled"]) if state else False,
        "queue_paused": bool(state["queue_paused"]) if state else False,
        "lan_notice": settings.runtime_mode == "lan",
        "features": {
            "phase1_txt2img": True,
            "phase2_edit": settings.enable_phase2_edit,
            "phase3_video": settings.enable_phase3_video,
            "chat_phase15": settings.enable_chat_phase15,
        },
    }
