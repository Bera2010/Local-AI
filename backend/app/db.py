from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.config import Settings, get_settings

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(settings: Settings | None = None) -> sqlite3.Connection:
    cfg = settings or get_settings()
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cfg.db_path), timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def get_db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def init_db(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    conn = connect(cfg)
    try:
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        conn.executescript(sql)
        now = utcnow_iso()
        conn.execute(
            """
            INSERT OR IGNORE INTO system_state (
                id, queue_paused, gaming_mode_enabled, gaming_vram_freed,
                gpu_mode, shutdown_requested, updated_at
            ) VALUES (1, 0, 0, 0, 'IMAGE', 0, ?)
            """,
            (now,),
        )
        _migrate_chat_columns(conn)
        from app.memory_store import init_memory_schema
        init_memory_schema(conn)
        _seed_models(conn)
    finally:
        conn.close()


def _migrate_chat_columns(conn: sqlite3.Connection) -> None:
    sess_cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
    if "owner_key" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN owner_key TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            UPDATE sessions
            SET owner_key = CASE
                WHEN role = 'admin' THEN 'admin'
                WHEN invite_id IS NOT NULL THEN 'invite:' || invite_id
                ELSE 'session:' || id
            END
            WHERE owner_key = ''
            """
        )

    conv_cols = {r[1] for r in conn.execute("PRAGMA table_info(chat_conversations)").fetchall()}
    if "owner_key" not in conv_cols:
        conn.execute("ALTER TABLE chat_conversations ADD COLUMN owner_key TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            UPDATE chat_conversations
            SET owner_key = COALESCE(
                (SELECT s.owner_key FROM sessions s WHERE s.id = chat_conversations.session_id),
                'session:' || session_id
            )
            WHERE owner_key = ''
            """
        )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_conv_owner ON chat_conversations(owner_key, updated_at DESC)")

    cols = {r[1] for r in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
    if "conversation_id" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN conversation_id TEXT")
    if "reasoning_content" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN reasoning_content TEXT NOT NULL DEFAULT ''")
    if "image_job_id" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN image_job_id TEXT")
    if "owner_key" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN owner_key TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            UPDATE chat_messages
            SET owner_key = COALESCE(
                (SELECT s.owner_key FROM sessions s WHERE s.id = chat_messages.session_id),
                'session:' || session_id
            )
            WHERE owner_key = ''
            """
        )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_messages_conv ON chat_messages(conversation_id, id ASC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_messages_owner ON chat_messages(owner_key, id ASC)")


def _seed_models(conn: sqlite3.Connection) -> None:
    models = [
        (
            "qwen_image_2_1_turbo_t2i",
            "Qwen-Image 2.1 Turbo (int8) - Text to Image",
            "txt2img",
            "comfyui",
            1,
            8,
            1.0,
            1024,
            1024,
            "Default fast model (8 steps). Uses ComfyUI 0.50.0 native TextEncodeQwenImage21 node.",
        ),
        (
            "qwen_image_2_1_base_t2i",
            "Qwen-Image 2.1 Base (int8) - High Quality",
            "txt2img",
            "comfyui",
            0,
            25,
            1.0,
            1024,
            1024,
            "Optional higher-quality mode (25 steps). Disabled until base checkpoint is downloaded.",
        ),
        (
            "qwen_image_2_1_turbo_edit",
            "Qwen-Image 2.1 Turbo (int8) - Image Edit",
            "img2img",
            "comfyui",
            0,
            8,
            1.0,
            1024,
            1024,
            "Phase 2 instruction edit using the same Qwen-Image 2.1 Turbo checkpoint.",
        ),
        (
            "mock_preview_t2i",
            "Mock Preview Generator",
            "txt2img",
            "mock",
            1,
            4,
            1.0,
            1024,
            1024,
            "Synthetic watermarked image generator for Phase 1 smoke testing without GPU models.",
        ),
    ]
    conn.executemany(
        """
        INSERT OR IGNORE INTO models (
            id, display_name, task_type, backend, enabled,
            default_steps, default_cfg, default_width, default_height, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        models,
    )

    existing_artifacts = conn.execute("SELECT COUNT(*) FROM model_artifacts").fetchone()[0]
    if existing_artifacts == 0:
        artifacts = [
            (
                "qwen_image_2_1_turbo_t2i",
                "unet",
                "qwen_image_2.1_turbo_int8_convrot.safetensors",
                "diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
            (
                "qwen_image_2_1_turbo_t2i",
                "clip",
                "qwen3vl_8b_int8_convrot.safetensors",
                "text_encoders/qwen3vl_8b_int8_convrot.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
            (
                "qwen_image_2_1_turbo_t2i",
                "vae",
                "qwen_image_2.1_vae_bf16.safetensors",
                "vae/qwen_image_2.1_vae_bf16.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
            (
                "qwen_image_2_1_base_t2i",
                "unet",
                "qwen_image_2.1_int8_convrot.safetensors",
                "diffusion_models/qwen_image_2.1_int8_convrot.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
            (
                "qwen_image_2_1_base_t2i",
                "clip",
                "qwen3vl_8b_int8_convrot.safetensors",
                "text_encoders/qwen3vl_8b_int8_convrot.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
            (
                "qwen_image_2_1_base_t2i",
                "vae",
                "qwen_image_2.1_vae_bf16.safetensors",
                "vae/qwen_image_2.1_vae_bf16.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
            (
                "qwen_image_2_1_turbo_edit",
                "unet",
                "qwen_image_2.1_turbo_int8_convrot.safetensors",
                "diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
            (
                "qwen_image_2_1_turbo_edit",
                "clip",
                "qwen3vl_8b_int8_convrot.safetensors",
                "text_encoders/qwen3vl_8b_int8_convrot.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
            (
                "qwen_image_2_1_turbo_edit",
                "vae",
                "qwen_image_2.1_vae_bf16.safetensors",
                "vae/qwen_image_2.1_vae_bf16.safetensors",
                "https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
            ),
        ]
        conn.executemany(
            """
            INSERT INTO model_artifacts (
                model_id, artifact_role, filename, rel_path, source_url
            ) VALUES (?, ?, ?, ?, ?)
            """,
            artifacts,
        )


def backup_db(settings: Settings | None = None) -> tuple[str, int]:
    cfg = settings or get_settings()
    cfg.backups_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"studio_{ts}.db"
    dst_path = cfg.backups_dir / filename
    src = connect(cfg)
    dst = sqlite3.connect(str(dst_path))
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA integrity_check;").fetchone()[0]
        if check != "ok":
            raise RuntimeError(f"Backup integrity check failed: {check}")
    finally:
        dst.close()
        src.close()
    return filename, dst_path.stat().st_size


def log_audit(
    conn: sqlite3.Connection,
    actor_role: str,
    action: str,
    target_id: str | None = None,
    detail: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_events (actor_role, action, target_id, detail, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (actor_role, action, target_id, detail, utcnow_iso()),
    )
