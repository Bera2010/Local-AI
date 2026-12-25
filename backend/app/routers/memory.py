from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import connect
from app.errors import api_error
from app.memory_store import (
    add_observation,
    delete_observation,
    list_observations,
    parse_extracted_observations,
    update_observation,
)
from app.security.deps import AuthContext, require_session
from app.worker.backends.chat_backend import build_chat_backend

router = APIRouter(prefix="/api/memory", tags=["memory"])


class MemoryCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    facts: str = Field(min_length=1, max_length=2000)
    category: str = Field(default="fact")
    concepts: str = Field(default="", max_length=300)
    pinned: bool = True


class MemoryUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    facts: str | None = Field(default=None, min_length=1, max_length=2000)
    category: str | None = None
    concepts: str | None = Field(default=None, max_length=300)
    pinned: bool | None = None


class MemoryDistillRequest(BaseModel):
    conversation_id: str = Field(min_length=4, max_length=64)


@router.get("")
def get_memories(q: str | None = None, limit: int = 50, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        items = list_observations(conn, owner_key=ctx.owner_key, query=q, limit=limit)
    finally:
        conn.close()
    return {"memories": items, "owner_key": ctx.owner_key}


@router.post("")
def create_memory(payload: MemoryCreateRequest, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        item = add_observation(
            conn,
            owner_key=ctx.owner_key,
            title=payload.title,
            facts=payload.facts,
            category=payload.category,
            concepts=payload.concepts,
            pinned=payload.pinned,
        )
    finally:
        conn.close()
    return item


@router.patch("/{obs_id}")
def patch_memory(obs_id: str, payload: MemoryUpdateRequest, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        updated = update_observation(
            conn,
            owner_key=ctx.owner_key,
            obs_id=obs_id,
            title=payload.title,
            facts=payload.facts,
            category=payload.category,
            concepts=payload.concepts,
            pinned=payload.pinned,
        )
    finally:
        conn.close()
    if not updated:
        return api_error(404, "NOT_FOUND", "Memory observation not found.")
    return updated


@router.delete("/{obs_id}")
def remove_memory(obs_id: str, ctx: AuthContext = Depends(require_session)):
    conn = connect()
    try:
        ok = delete_observation(conn, owner_key=ctx.owner_key, obs_id=obs_id)
    finally:
        conn.close()
    if not ok:
        return api_error(404, "NOT_FOUND", "Memory observation not found.")
    return {"ok": True, "id": obs_id}


@router.post("/distill")
def distill_conversation(payload: MemoryDistillRequest, ctx: AuthContext = Depends(require_session)):
    """claude-mem style distillation scoped strictly to caller's owner_key."""
    settings = get_settings()
    conn = connect(settings)
    try:
        rows = conn.execute(
            """
            SELECT role, content FROM chat_messages
            WHERE owner_key = ? AND conversation_id = ? AND image_job_id IS NULL
            ORDER BY id DESC LIMIT 20
            """,
            (ctx.owner_key, payload.conversation_id),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return {"saved": [], "count": 0}

    transcript = "\n".join(f"{r['role'].upper()}: {r['content'][:600]}" for r in reversed(rows))
    prompt = (
        "Extract durable user facts, preferences, hardware/project details, or decisions from this chat "
        "into a JSON array of objects with keys: title, category (preference|fact|decision|project|note), "
        "facts, concepts. Ignore trivial greetings. Return ONLY valid JSON array (or [] if nothing worth saving).\n\n"
        f"{transcript}"
    )
    backend = build_chat_backend(settings)
    try:
        raw = backend.reply([{"role": "user", "content": prompt}], reasoning=False)
    except Exception as exc:
        return api_error(502, "CHAT_BACKEND_ERROR", f"Memory distillation failed: {exc}")

    parsed = parse_extracted_observations(raw)
    saved = []
    conn = connect(settings)
    try:
        for obs in parsed:
            saved.append(
                add_observation(
                    conn,
                    owner_key=ctx.owner_key,
                    title=obs["title"],
                    facts=obs["facts"],
                    category=obs["category"],
                    concepts=obs["concepts"],
                    pinned=False,
                    source_conversation_id=payload.conversation_id,
                )
            )
    finally:
        conn.close()
    return {"saved": saved, "count": len(saved)}
