from __future__ import annotations

import io
import json
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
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

ALLOWED_TEXT_EXTS = {
    ".txt", ".md", ".py", ".js", ".ts", ".tsx", ".jsx", ".json",
    ".csv", ".yaml", ".yml", ".log", ".html", ".css", ".sql", ".sh", ".ps1",
}
MAX_EXTRACT_BYTES = 4 * 1024 * 1024
MAX_EXTRACT_CHARS = 24_000


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="New Chat", max_length=120)
    system_prompt: str = Field(default="", max_length=2000)


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    system_prompt: str | None = Field(default=None, max_length=2000)


class ChatSendRequest(BaseModel):
    message: str = Field(default="", max_length=4000)
    reasoning: bool = False
    conversation_id: str | None = None
    system_prompt: str | None = Field(default=None, max_length=2000)
    regenerate: bool = False
    attachment_name: str | None = Field(default=None, max_length=200)
    attachment_text: str | None = Field(default=None, max_length=28000)


class AttachJobRequest(BaseModel):
    conversation_id: str | None = None
    prompt: str = Field(min_length=1, max_length=2000)
    job_id: str = Field(min_length=4, max_length=64)
    label: str = Field(default="Generated image", max_length=120)


def _auto_title(text: str) -> str:
    clean = " ".join((text or "").strip().split())
    return (clean[:48] + "...") if len(clean) > 48 else (clean or "New Chat")


def _ensure_conversation(
    conn,
    session_id: str,
    conv_id: str | None,
    title_hint: str,
    system_prompt: str | None = None,
) -> dict:
    now = utcnow_iso()
    if conv_id:
        row = conn.execute(
            "SELECT * FROM chat_conversations WHERE id = ? AND session_id = ?",
            (conv_id, session_id),
        ).fetchone()
        if row:
            if system_prompt is not None and system_prompt != row["system_prompt"]:
                conn.execute(
                    "UPDATE chat_conversations SET system_prompt = ?, updated_at = ? WHERE id = ?",
                    (system_prompt, now, conv_id),
                )
                row = conn.execute("SELECT * FROM chat_conversations WHERE id = ?", (conv_id,)).fetchone()
            return dict(row)

    new_id = secrets.token_hex(8)
    title = _auto_title(title_hint)
    sp = (system_prompt or "").strip()
    conn.execute(
        """
        INSERT INTO chat_conversations (id, session_id, title, system_prompt, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (new_id, session_id, title, sp, now, now),
    )
    return dict(conn.execute("SELECT * FROM chat_conversations WHERE id = ?", (new_id,)).fetchone())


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
        "phase2_edit_enabled": settings.enable_phase2_edit,
        "thresholds_gib": {
            "min_start_ram": MIN_START_RAM_GIB,
            "stop_ram": STOP_RAM_GIB,
            "stop_commit": STOP_COMMIT_GIB,
        },
        "ram_free_gib": ram.get("free_gib"),
        "commit_free_gib": ram.get("commit_free_gib"),
        "message_count": msg_count,
    }


@router.get("/conversations")
def list_conversations(ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id, title, system_prompt, created_at, updated_at
            FROM chat_conversations
            WHERE session_id = ?
            ORDER BY updated_at DESC
            LIMIT 100
            """,
            (ctx.session_id,),
        ).fetchall()
    finally:
        conn.close()
    return {"conversations": [dict(r) for r in rows]}


@router.post("/conversations")
def create_conversation(payload: ConversationCreateRequest, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        conv = _ensure_conversation(conn, ctx.session_id, None, payload.title, payload.system_prompt)
    finally:
        conn.close()
    return conv


@router.patch("/conversations/{conv_id}")
def update_conversation(conv_id: str, payload: ConversationUpdateRequest, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        row = conn.execute(
            "SELECT * FROM chat_conversations WHERE id = ? AND session_id = ?",
            (conv_id, ctx.session_id),
        ).fetchone()
        if not row:
            return api_error(404, "NOT_FOUND", "Conversation not found.")
        title = payload.title.strip() if payload.title is not None else row["title"]
        sp = payload.system_prompt.strip() if payload.system_prompt is not None else row["system_prompt"]
        conn.execute(
            "UPDATE chat_conversations SET title = ?, system_prompt = ?, updated_at = ? WHERE id = ?",
            (title, sp, utcnow_iso(), conv_id),
        )
        updated = conn.execute("SELECT * FROM chat_conversations WHERE id = ?", (conv_id,)).fetchone()
    finally:
        conn.close()
    return dict(updated)


@router.delete("/conversations/{conv_id}")
def delete_conversation(conv_id: str, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        cur = conn.execute(
            "DELETE FROM chat_conversations WHERE id = ? AND session_id = ?",
            (conv_id, ctx.session_id),
        )
        if cur.rowcount == 0:
            return api_error(404, "NOT_FOUND", "Conversation not found.")
    finally:
        conn.close()
    return {"ok": True, "id": conv_id}


@router.get("")
def get_history(limit: int = 80, conversation_id: str | None = None, ctx: AuthContext = Depends(require_session)):
    limit = max(1, min(200, limit))
    conn = connect()
    try:
        if conversation_id:
            rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, reasoning_content, image_job_id,
                       reasoning_enabled, backend, created_at
                FROM chat_messages
                WHERE session_id = ? AND conversation_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (ctx.session_id, conversation_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, reasoning_content, image_job_id,
                       reasoning_enabled, backend, created_at
                FROM chat_messages
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (ctx.session_id, limit),
            ).fetchall()
    finally:
        conn.close()
    return {"messages": [dict(r) for r in reversed(rows)]}


@router.delete("")
def clear_history(conversation_id: str | None = None, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        if conversation_id:
            cur = conn.execute(
                "DELETE FROM chat_messages WHERE session_id = ? AND conversation_id = ?",
                (ctx.session_id, conversation_id),
            )
        else:
            cur = conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (ctx.session_id,))
    finally:
        conn.close()
    return {"ok": True, "deleted": cur.rowcount}


@router.post("/extract-file")
async def extract_file(
    file: UploadFile = File(...),
    _ctx: AuthContext = Depends(require_session),
):
    filename = Path(file.filename or "attachment.txt").name
    ext = Path(filename).suffix.lower()
    raw = await file.read()
    if len(raw) == 0:
        return api_error(422, "VALIDATION_ERROR", "Uploaded file is empty.")
    if len(raw) > MAX_EXTRACT_BYTES:
        return api_error(413, "UPLOAD_TOO_LARGE", "Attachment exceeds 4 MiB limit.")

    text = ""
    if ext == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            pages = [page.extract_text() or "" for page in reader.pages[:40]]
            text = "\n\n".join(p.strip() for p in pages if p.strip())
        except Exception as exc:
            return api_error(422, "VALIDATION_ERROR", f"Failed to extract PDF text: {exc}")
    elif ext in ALLOWED_TEXT_EXTS:
        try:
            text = raw.decode("utf-8", errors="replace")
        except Exception as exc:
            return api_error(422, "VALIDATION_ERROR", f"Failed to decode text file: {exc}")
    else:
        return api_error(
            415,
            "UNSUPPORTED_MEDIA_TYPE",
            f"Unsupported attachment type '{ext}'. Allowed: PDF and common text/code files.",
        )

    truncated = len(text) > MAX_EXTRACT_CHARS
    if truncated:
        text = text[:MAX_EXTRACT_CHARS] + "\n...[truncated]..."
    return {
        "filename": filename,
        "chars": len(text),
        "truncated": truncated,
        "text": text,
    }


@router.post("/attach-job")
def attach_job_to_chat(payload: AttachJobRequest, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        conv = _ensure_conversation(conn, ctx.session_id, payload.conversation_id, f"/img {payload.prompt}")
        now = utcnow_iso()
        conn.execute(
            """
            INSERT INTO chat_messages (session_id, conversation_id, role, content, backend, created_at)
            VALUES (?, ?, 'user', ?, 'comfyui', ?)
            """,
            (ctx.session_id, conv["id"], f"/img {payload.prompt}", now),
        )
        conn.execute(
            """
            INSERT INTO chat_messages (session_id, conversation_id, role, content, image_job_id, backend, created_at)
            VALUES (?, ?, 'assistant', ?, ?, 'comfyui', ?)
            """,
            (ctx.session_id, conv["id"], payload.label, payload.job_id, now),
        )
        conn.execute("UPDATE chat_conversations SET updated_at = ? WHERE id = ?", (now, conv["id"]))
    finally:
        conn.close()
    return {"ok": True, "conversation_id": conv["id"]}


def _prepare_chat_turn(payload: ChatSendRequest, ctx: AuthContext):
    settings = get_settings()
    if not payload.regenerate:
        safe, why = check_prompt_safety(payload.message, max_length=4000)
        if not safe:
            return None, api_error(422, "SAFETY_POLICY_VIOLATION", why or "Message rejected.")

    conn = connect(settings)
    try:
        state = conn.execute("SELECT gpu_mode, gaming_mode_enabled FROM system_state WHERE id = 1").fetchone()
        if state and state["gaming_mode_enabled"]:
            return None, api_error(409, "QUEUE_PAUSED", "Gaming mode is enabled.")

        running_img = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('RUNNING', 'CANCELLING')"
        ).fetchone()[0]
        if running_img > 0:
            return None, api_error(409, "GPU_BUSY", "An image job is currently running. Wait for it to finish before chatting.")

        current_mode = state["gpu_mode"] if state else "IMAGE"
        if settings.enable_chat_phase15:
            ok, mem_reason = check_chat_memory_gate(starting=(current_mode != "CHAT"))
            if not ok:
                return None, api_error(503, "CHAT_LOW_MEMORY", mem_reason or "Insufficient RAM for chat.")

        if current_mode != "CHAT":
            if settings.inference_backend == "comfyui":
                ComfyUIBackend(settings).free_vram()
            conn.execute(
                "UPDATE system_state SET gpu_mode = 'CHAT', updated_at = ? WHERE id = 1",
                (utcnow_iso(),),
            )

        conv = _ensure_conversation(
            conn,
            ctx.session_id,
            payload.conversation_id,
            payload.message or "New Chat",
            payload.system_prompt,
        )
        now = utcnow_iso()
        backend = build_chat_backend(settings)

        if payload.regenerate:
            last_row = conn.execute(
                "SELECT id, role FROM chat_messages WHERE session_id = ? AND conversation_id = ? ORDER BY id DESC LIMIT 1",
                (ctx.session_id, conv["id"]),
            ).fetchone()
            if last_row and last_row["role"] == "assistant":
                conn.execute("DELETE FROM chat_messages WHERE id = ?", (last_row["id"],))
        else:
            user_content = payload.message.strip()
            if payload.attachment_text:
                fname = payload.attachment_name or "attachment"
                user_content = f"[Attached file: {fname}]\n```\n{payload.attachment_text}\n```\n\n{user_content}"
            conn.execute(
                """
                INSERT INTO chat_messages (
                    session_id, conversation_id, role, content, reasoning_enabled, backend, created_at
                ) VALUES (?, ?, 'user', ?, ?, ?, ?)
                """,
                (ctx.session_id, conv["id"], user_content, 1 if payload.reasoning else 0, backend.name, now),
            )
            if conv["title"] == "New Chat":
                conn.execute(
                    "UPDATE chat_conversations SET title = ?, updated_at = ? WHERE id = ?",
                    (_auto_title(payload.message), now, conv["id"]),
                )
            else:
                conn.execute("UPDATE chat_conversations SET updated_at = ? WHERE id = ?", (now, conv["id"]))

        hist_rows = conn.execute(
            """
            SELECT role, content FROM chat_messages
            WHERE session_id = ? AND conversation_id = ? AND image_job_id IS NULL
            ORDER BY id DESC LIMIT 20
            """,
            (ctx.session_id, conv["id"]),
        ).fetchall()
        messages = [{"role": r["role"], "content": r["content"]} for r in reversed(hist_rows)]
        sys_prompt = (payload.system_prompt if payload.system_prompt is not None else conv["system_prompt"]).strip()
        if sys_prompt:
            messages = [{"role": "system", "content": sys_prompt}] + messages
    finally:
        conn.close()

    return (settings, backend, conv, messages), None


@router.post("")
def send_message(payload: ChatSendRequest, ctx: AuthContext = Depends(require_session)):
    prepared, err = _prepare_chat_turn(payload, ctx)
    if err is not None:
        return err
    settings, backend, conv, messages = prepared

    try:
        reply_text = backend.reply(messages, reasoning=payload.reasoning)
    except Exception as exc:
        return api_error(502, "CHAT_BACKEND_ERROR", f"Chat backend failed: {exc}")

    conn = connect(settings)
    try:
        now = utcnow_iso()
        conn.execute(
            """
            INSERT INTO chat_messages (
                session_id, conversation_id, role, content, reasoning_enabled, backend, created_at
            ) VALUES (?, ?, 'assistant', ?, ?, ?, ?)
            """,
            (ctx.session_id, conv["id"], reply_text, 1 if payload.reasoning else 0, backend.name, now),
        )
        conn.execute("UPDATE chat_conversations SET updated_at = ? WHERE id = ?", (now, conv["id"]))
    finally:
        conn.close()

    return {
        "reply": reply_text,
        "conversation_id": conv["id"],
        "backend": backend.name,
        "reasoning": payload.reasoning,
        "gpu_mode": "CHAT",
    }


@router.post("/stream")
def send_message_stream(payload: ChatSendRequest, ctx: AuthContext = Depends(require_session)):
    prepared, err = _prepare_chat_turn(payload, ctx)
    if err is not None:
        return err
    settings, backend, conv, messages = prepared

    def event_gen():
        yield f"data: {json.dumps({'conversation_id': conv['id'], 'title': conv['title']}, ensure_ascii=False)}\n\n"
        content_chunks: list[str] = []
        reasoning_chunks: list[str] = []
        try:
            for kind, text in backend.stream_reply(messages, reasoning=payload.reasoning):
                if kind == "reasoning":
                    reasoning_chunks.append(text)
                    yield f"data: {json.dumps({'reasoning': text}, ensure_ascii=False)}\n\n"
                else:
                    content_chunks.append(text)
                    yield f"data: {json.dumps({'delta': text}, ensure_ascii=False)}\n\n"
            full_reply = "".join(content_chunks)
            full_reasoning = "".join(reasoning_chunks)
            c2 = connect(settings)
            try:
                now = utcnow_iso()
                c2.execute(
                    """
                    INSERT INTO chat_messages (
                        session_id, conversation_id, role, content, reasoning_content,
                        reasoning_enabled, backend, created_at
                    ) VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?)
                    """,
                    (
                        ctx.session_id,
                        conv["id"],
                        full_reply,
                        full_reasoning,
                        1 if payload.reasoning else 0,
                        backend.name,
                        now,
                    ),
                )
                c2.execute("UPDATE chat_conversations SET updated_at = ? WHERE id = ?", (now, conv["id"]))
            finally:
                c2.close()
            yield f"data: {json.dumps({'done': True, 'conversation_id': conv['id'], 'backend': backend.name, 'gpu_mode': 'CHAT'})}\n\n"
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
