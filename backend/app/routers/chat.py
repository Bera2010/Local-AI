from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import connect, utcnow_iso
from app.errors import api_error
from app.safety import check_prompt_safety
from app.security.deps import AuthContext, require_session
from app.telemetry import get_ram_stats
from app.worker.backends.chat_backend import (
    MIN_START_RAM_GIB,
    STOP_COMMIT_GIB,
    STOP_RAM_GIB,
    build_chat_backend,
    check_chat_memory_gate,
)
from app.worker.backends.comfyui_backend import ComfyUIBackend

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatSendRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    reasoning: bool = False


@router.get("/status")
def chat_status(ctx: AuthContext = Depends(require_session)):
    settings = get_settings()
    conn = connect(settings)
    try:
        state = conn.execute("SELECT gpu_mode, gaming_mode_enabled FROM system_state WHERE id = 1").fetchone()
        msg_count = conn.execute(
            "SELECT COUNT(*) FROM chat_messages WHERE session_id = ?",
            (ctx.session_id,),
        ).fetchone()[0]
    finally:
        conn.close()

    ram = get_ram_stats()
    ok, reason = check_chat_memory_gate(starting=(state["gpu_mode"] != "CHAT") if state else True)
    return {
        "enabled": settings.enable_chat_phase15,
        "backend": "strata" if settings.enable_chat_phase15 else "mock",
        "model": "Qwen4-35B-A3B UD-IQ4_XS",
        "gpu_mode": state["gpu_mode"] if state else "IMAGE",
        "gaming_mode": bool(state["gaming_mode_enabled"]) if state else False,
        "memory_ok": ok,
        "memory_reason": reason,
        "thresholds_gib": {
            "min_start_ram": MIN_START_RAM_GIB,
            "stop_ram": STOP_RAM_GIB,
            "stop_commit": STOP_COMMIT_GIB,
        },
        "ram_free_gib": ram.get("free_gib"),
        "commit_free_gib": ram.get("commit_free_gib"),
        "message_count": msg_count,
    }


@router.get("")
def get_history(limit: int = 50, ctx: AuthContext = Depends(require_session)):
    limit = max(1, min(200, limit))
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id, role, content, reasoning_enabled, backend, created_at
            FROM chat_messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (ctx.session_id, limit),
        ).fetchall()
    finally:
        conn.close()
    items = [dict(r) for r in reversed(rows)]
    return {"messages": items}


@router.delete("")
def clear_history(ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (ctx.session_id,))
    finally:
        conn.close()
    return {"ok": True, "deleted": cur.rowcount}


@router.post("")
def send_message(payload: ChatSendRequest, ctx: AuthContext = Depends(require_session)):
    settings = get_settings()
    safe, why = check_prompt_safety(payload.message, max_length=4000)
    if not safe:
        return api_error(422, "SAFETY_POLICY_VIOLATION", why or "Message rejected.")

    conn = connect(settings)
    try:
        state = conn.execute("SELECT gpu_mode, gaming_mode_enabled FROM system_state WHERE id = 1").fetchone()
        if state and state["gaming_mode_enabled"]:
            return api_error(409, "QUEUE_PAUSED", "Gaming mode is enabled.")

        running_img = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('RUNNING', 'CANCELLING')"
        ).fetchone()[0]
        if running_img > 0:
            return api_error(409, "GPU_BUSY", "An image job is currently running. Wait for it to finish before chatting.")

        current_mode = state["gpu_mode"] if state else "IMAGE"
        if settings.enable_chat_phase15:
            ok, mem_reason = check_chat_memory_gate(starting=(current_mode != "CHAT"))
            if not ok:
                return api_error(503, "CHAT_LOW_MEMORY", mem_reason or "Insufficient RAM for chat.")

        if current_mode != "CHAT":
            if settings.inference_backend == "comfyui":
                ComfyUIBackend(settings).free_vram()
            conn.execute(
                "UPDATE system_state SET gpu_mode = 'CHAT', updated_at = ? WHERE id = 1",
                (utcnow_iso(),),
            )

        now = utcnow_iso()
        backend = build_chat_backend(settings)
        conn.execute(
            """
            INSERT INTO chat_messages (session_id, role, content, reasoning_enabled, backend, created_at)
            VALUES (?, 'user', ?, ?, ?, ?)
            """,
            (ctx.session_id, payload.message.strip(), 1 if payload.reasoning else 0, backend.name, now),
        )
        hist_rows = conn.execute(
            "SELECT role, content FROM chat_messages WHERE session_id = ? ORDER BY id DESC LIMIT 20",
            (ctx.session_id,),
        ).fetchall()
        messages = [{"role": r["role"], "content": r["content"]} for r in reversed(hist_rows)]

        try:
            reply_text = backend.reply(messages, reasoning=payload.reasoning)
        except Exception as exc:
            return api_error(502, "CHAT_BACKEND_ERROR", f"Chat backend failed: {exc}")

        reply_now = utcnow_iso()
        conn.execute(
            """
            INSERT INTO chat_messages (session_id, role, content, reasoning_enabled, backend, created_at)
            VALUES (?, 'assistant', ?, ?, ?, ?)
            """,
            (ctx.session_id, reply_text, 1 if payload.reasoning else 0, backend.name, reply_now),
        )
    finally:
        conn.close()

    return {
        "reply": reply_text,
        "backend": backend.name,
        "reasoning": payload.reasoning,
        "gpu_mode": "CHAT",
    }


@router.post("/stream")
def send_message_stream(payload: ChatSendRequest, ctx: AuthContext = Depends(require_session)):
    settings = get_settings()
    safe, why = check_prompt_safety(payload.message, max_length=4000)
    if not safe:
        return api_error(422, "SAFETY_POLICY_VIOLATION", why or "Message rejected.")

    conn = connect(settings)
    try:
        state = conn.execute("SELECT gpu_mode, gaming_mode_enabled FROM system_state WHERE id = 1").fetchone()
        if state and state["gaming_mode_enabled"]:
            return api_error(409, "QUEUE_PAUSED", "Gaming mode is enabled.")

        running_img = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('RUNNING', 'CANCELLING')"
        ).fetchone()[0]
        if running_img > 0:
            return api_error(409, "GPU_BUSY", "An image job is currently running. Wait for it to finish before chatting.")

        current_mode = state["gpu_mode"] if state else "IMAGE"
        if settings.enable_chat_phase15:
            ok, mem_reason = check_chat_memory_gate(starting=(current_mode != "CHAT"))
            if not ok:
                return api_error(503, "CHAT_LOW_MEMORY", mem_reason or "Insufficient RAM for chat.")

        if current_mode != "CHAT":
            if settings.inference_backend == "comfyui":
                ComfyUIBackend(settings).free_vram()
            conn.execute(
                "UPDATE system_state SET gpu_mode = 'CHAT', updated_at = ? WHERE id = 1",
                (utcnow_iso(),),
            )

        now = utcnow_iso()
        backend = build_chat_backend(settings)
        conn.execute(
            """
            INSERT INTO chat_messages (session_id, role, content, reasoning_enabled, backend, created_at)
            VALUES (?, 'user', ?, ?, ?, ?)
            """,
            (ctx.session_id, payload.message.strip(), 1 if payload.reasoning else 0, backend.name, now),
        )
        hist_rows = conn.execute(
            "SELECT role, content FROM chat_messages WHERE session_id = ? ORDER BY id DESC LIMIT 20",
            (ctx.session_id,),
        ).fetchall()
        messages = [{"role": r["role"], "content": r["content"]} for r in reversed(hist_rows)]
    finally:
        conn.close()

    def event_gen():
        chunks: list[str] = []
        try:
            for delta in backend.stream_reply(messages, reasoning=payload.reasoning):
                chunks.append(delta)
                yield f"data: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
            full_reply = "".join(chunks)
            c2 = connect(settings)
            try:
                c2.execute(
                    """
                    INSERT INTO chat_messages (session_id, role, content, reasoning_enabled, backend, created_at)
                    VALUES (?, 'assistant', ?, ?, ?, ?)
                    """,
                    (ctx.session_id, full_reply, 1 if payload.reasoning else 0, backend.name, utcnow_iso()),
                )
            finally:
                c2.close()
            yield f"data: {json.dumps({'done': True, 'backend': backend.name, 'gpu_mode': 'CHAT'})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'error': f'Chat backend failed: {exc}'})}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
