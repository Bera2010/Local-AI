from __future__ import annotations

import json
import re
import secrets
import sqlite3
from typing import Any

from app.db import utcnow_iso

_PRIVATE_RE = re.compile(r"<private>.*?</private>", re.IGNORECASE | re.DOTALL)

# Zero-latency patterns for automatic claude-mem-style observation capture
_AUTO_MEMORY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?:nhớ\s+rằng|hãy\s+nhớ|ghi\s+nhớ|remember\s+that|don'?t\s+forget)\s*[:,-]?\s*(.+)", re.IGNORECASE), "fact"),
    (re.compile(r"(?:tên\s+(?:tôi|mình)\s+là|my\s+name\s+is|call\s+me)\s+([^\n.!?]{2,80})", re.IGNORECASE), "preference"),
    (re.compile(r"(?:tôi|mình)\s+(?:thích|muốn\s+luôn|đang\s+dùng|dùng\s+máy)\s+([^\n.!?]{4,140})", re.IGNORECASE), "preference"),
    (re.compile(r"(?:i\s+prefer|always\s+respond|always\s+answer|luôn\s+trả\s+lời)\s+([^\n.!?]{4,140})", re.IGNORECASE), "preference"),
]


def strip_private(text: str) -> str:
    return _PRIVATE_RE.sub("[redacted]", text or "").strip()


def init_memory_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS memory_observations (
            id TEXT PRIMARY KEY,
            owner_key TEXT NOT NULL DEFAULT 'admin',
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'fact' CHECK (category IN ('preference', 'fact', 'decision', 'project', 'note')),
            facts TEXT NOT NULL,
            concepts TEXT NOT NULL DEFAULT '',
            pinned INTEGER NOT NULL DEFAULT 0,
            source_conversation_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_mem_obs_updated ON memory_observations(pinned DESC, updated_at DESC);

        CREATE VIRTUAL TABLE IF NOT EXISTS memory_observations_fts USING fts5(
            obs_id UNINDEXED,
            title,
            facts,
            concepts
        );
        """
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(memory_observations)").fetchall()}
    if "owner_key" not in cols:
        conn.execute("ALTER TABLE memory_observations ADD COLUMN owner_key TEXT NOT NULL DEFAULT 'admin'")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mem_obs_owner ON memory_observations(owner_key, pinned DESC, updated_at DESC)")


def add_observation(
    conn: sqlite3.Connection,
    owner_key: str,
    title: str,
    facts: str,
    category: str = "fact",
    concepts: str = "",
    pinned: bool = False,
    source_conversation_id: str | None = None,
) -> dict[str, Any]:
    clean_title = strip_private(title)[:120] or "Memory"
    clean_facts = strip_private(facts)[:2000]
    clean_concepts = strip_private(concepts)[:300]
    cat = category if category in ("preference", "fact", "decision", "project", "note") else "fact"

    # Deduplicate only within the same owner_key
    existing = conn.execute(
        "SELECT * FROM memory_observations WHERE owner_key = ? AND lower(trim(facts)) = lower(trim(?)) LIMIT 1",
        (owner_key, clean_facts),
    ).fetchone()
    if existing:
        if pinned and not existing["pinned"]:
            conn.execute(
                "UPDATE memory_observations SET pinned = 1, updated_at = ? WHERE id = ?",
                (utcnow_iso(), existing["id"]),
            )
            existing = conn.execute("SELECT * FROM memory_observations WHERE id = ?", (existing["id"],)).fetchone()
        return dict(existing)

    obs_id = secrets.token_hex(8)
    now = utcnow_iso()
    conn.execute(
        """
        INSERT INTO memory_observations (
            id, owner_key, title, category, facts, concepts, pinned, source_conversation_id, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (obs_id, owner_key, clean_title, cat, clean_facts, clean_concepts, 1 if pinned else 0, source_conversation_id, now, now),
    )
    conn.execute(
        "INSERT INTO memory_observations_fts (obs_id, title, facts, concepts) VALUES (?, ?, ?, ?)",
        (obs_id, clean_title, clean_facts, clean_concepts),
    )
    return dict(conn.execute("SELECT * FROM memory_observations WHERE id = ?", (obs_id,)).fetchone())


def update_observation(
    conn: sqlite3.Connection,
    owner_key: str,
    obs_id: str,
    title: str | None = None,
    facts: str | None = None,
    category: str | None = None,
    concepts: str | None = None,
    pinned: bool | None = None,
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM memory_observations WHERE id = ? AND owner_key = ?",
        (obs_id, owner_key),
    ).fetchone()
    if not row:
        return None
    new_title = strip_private(title)[:120] if title is not None else row["title"]
    new_facts = strip_private(facts)[:2000] if facts is not None else row["facts"]
    new_cat = category if category in ("preference", "fact", "decision", "project", "note") else row["category"]
    new_concepts = strip_private(concepts)[:300] if concepts is not None else row["concepts"]
    new_pinned = (1 if pinned else 0) if pinned is not None else row["pinned"]
    now = utcnow_iso()

    conn.execute(
        """
        UPDATE memory_observations
        SET title = ?, category = ?, facts = ?, concepts = ?, pinned = ?, updated_at = ?
        WHERE id = ? AND owner_key = ?
        """,
        (new_title, new_cat, new_facts, new_concepts, new_pinned, now, obs_id, owner_key),
    )
    conn.execute("DELETE FROM memory_observations_fts WHERE obs_id = ?", (obs_id,))
    conn.execute(
        "INSERT INTO memory_observations_fts (obs_id, title, facts, concepts) VALUES (?, ?, ?, ?)",
        (obs_id, new_title, new_facts, new_concepts),
    )
    return dict(conn.execute("SELECT * FROM memory_observations WHERE id = ?", (obs_id,)).fetchone())


def delete_observation(conn: sqlite3.Connection, owner_key: str, obs_id: str) -> bool:
    row = conn.execute(
        "SELECT id FROM memory_observations WHERE id = ? AND owner_key = ?",
        (obs_id, owner_key),
    ).fetchone()
    if not row:
        return False
    conn.execute("DELETE FROM memory_observations_fts WHERE obs_id = ?", (obs_id,))
    cur = conn.execute("DELETE FROM memory_observations WHERE id = ? AND owner_key = ?", (obs_id, owner_key))
    return cur.rowcount > 0


def list_observations(
    conn: sqlite3.Connection,
    owner_key: str,
    query: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    limit = max(1, min(100, limit))
    q = (query or "").strip()
    if not q:
        rows = conn.execute(
            "SELECT * FROM memory_observations WHERE owner_key = ? ORDER BY pinned DESC, updated_at DESC LIMIT ?",
            (owner_key, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    tokens = re.findall(r"[\w\u00C0-\u024F\u1E00-\u1EFF]{2,}", q, flags=re.UNICODE)
    if not tokens:
        return []
    fts_query = " OR ".join(f'"{t}"' for t in tokens[:10])
    try:
        rows = conn.execute(
            """
            SELECT m.*
            FROM memory_observations_fts f
            JOIN memory_observations m ON m.id = f.obs_id
            WHERE m.owner_key = ? AND memory_observations_fts MATCH ?
            ORDER BY m.pinned DESC, bm25(memory_observations_fts) ASC
            LIMIT ?
            """,
            (owner_key, fts_query, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.OperationalError:
        like = f"%{q}%"
        rows = conn.execute(
            """
            SELECT * FROM memory_observations
            WHERE owner_key = ? AND (title LIKE ? OR facts LIKE ? OR concepts LIKE ?)
            ORDER BY pinned DESC, updated_at DESC LIMIT ?
            """,
            (owner_key, like, like, like, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def build_progressive_memory_block(
    conn: sqlite3.Connection,
    owner_key: str,
    user_message: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Progressive disclosure (claude-mem style) scoped strictly to owner_key."""
    pinned = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM memory_observations WHERE owner_key = ? AND pinned = 1 ORDER BY updated_at DESC LIMIT 8",
            (owner_key,),
        ).fetchall()
    ]
    matched = list_observations(conn, owner_key=owner_key, query=user_message, limit=5)

    seen: set[str] = set()
    selected: list[dict[str, Any]] = []
    for item in pinned + matched:
        if item["id"] not in seen:
            seen.add(item["id"])
            selected.append(item)
        if len(selected) >= 10:
            break

    if not selected:
        return "", []

    lines = ["[Persistent Memory — use these remembered facts/preferences naturally when relevant:]"]
    for m in selected:
        tag = f"{m['category']}" + (", pinned" if m["pinned"] else "")
        lines.append(f"- ({tag}) {m['title']}: {m['facts']}")
    return "\n".join(lines), selected


def auto_capture_from_user_message(
    conn: sqlite3.Connection,
    owner_key: str,
    user_message: str,
    conversation_id: str | None = None,
) -> dict[str, Any] | None:
    text = strip_private(user_message)
    if not text or len(text) > 600:
        return None
    for pat, cat in _AUTO_MEMORY_PATTERNS:
        m = pat.search(text)
        if m:
            fact = text.strip()
            title = (m.group(1).strip()[:60] if m.groups() else fact[:60])
            return add_observation(
                conn,
                owner_key=owner_key,
                title=title,
                facts=fact,
                category=cat,
                concepts=cat,
                pinned=(cat == "preference"),
                source_conversation_id=conversation_id,
            )
    return None


def parse_extracted_observations(raw_llm_output: str) -> list[dict[str, str]]:
    """Parse JSON array of observations distilled by Qwen4."""
    text = (raw_llm_output or "").strip()
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    try:
        items = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return []
    if not isinstance(items, list):
        return []
    out: list[dict[str, str]] = []
    for it in items[:8]:
        if not isinstance(it, dict):
            continue
        facts = str(it.get("facts") or it.get("fact") or "").strip()
        if len(facts) < 5:
            continue
        out.append(
            {
                "title": str(it.get("title") or facts[:48]).strip()[:100],
                "category": str(it.get("category") or "fact").strip().lower(),
                "facts": facts[:1000],
                "concepts": str(it.get("concepts") or "").strip()[:200],
            }
        )
    return out
