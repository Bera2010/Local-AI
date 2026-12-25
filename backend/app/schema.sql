PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS system_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    queue_paused INTEGER NOT NULL DEFAULT 0,
    pause_reason TEXT,
    gaming_mode_enabled INTEGER NOT NULL DEFAULT 0,
    gaming_vram_freed INTEGER NOT NULL DEFAULT 0,
    gpu_mode TEXT NOT NULL DEFAULT 'IMAGE' CHECK (gpu_mode IN ('IMAGE', 'CHAT')),
    shutdown_requested INTEGER NOT NULL DEFAULT 0,
    worker_heartbeat_at TEXT,
    worker_pid INTEGER,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_credentials (
    role TEXT PRIMARY KEY CHECK (role IN ('user', 'admin')),
    salt_hex TEXT NOT NULL,
    hash_hex TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invites (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    code_prefix TEXT NOT NULL,
    code_hash TEXT NOT NULL UNIQUE,
    max_uses INTEGER NOT NULL DEFAULT 1,
    uses_count INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT,
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
    owner_key TEXT NOT NULL DEFAULT 'user:session',
    csrf_token TEXT NOT NULL,
    invite_id TEXT REFERENCES invites(id) ON DELETE SET NULL,
    admin_stepup_until TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS login_attempts (
    ip TEXT PRIMARY KEY,
    fail_count INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS models (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    task_type TEXT NOT NULL CHECK (task_type IN ('txt2img', 'img2img', 'video')),
    backend TEXT NOT NULL CHECK (backend IN ('mock', 'comfyui')),
    enabled INTEGER NOT NULL DEFAULT 1,
    default_steps INTEGER NOT NULL DEFAULT 8,
    default_cfg REAL NOT NULL DEFAULT 1.0,
    default_width INTEGER NOT NULL DEFAULT 1024,
    default_height INTEGER NOT NULL DEFAULT 1024,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS model_artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id TEXT NOT NULL REFERENCES models(id) ON DELETE CASCADE,
    artifact_role TEXT NOT NULL CHECK (artifact_role IN ('unet', 'clip', 'vae')),
    filename TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    sha256 TEXT,
    size_bytes INTEGER,
    source_url TEXT,
    license TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    task_type TEXT NOT NULL CHECK (task_type IN ('txt2img', 'img2img')),
    model_id TEXT NOT NULL REFERENCES models(id),
    status TEXT NOT NULL CHECK (status IN (
        'QUEUED', 'RUNNING', 'CANCELLING', 'SUCCEEDED',
        'FAILED', 'CANCELLED', 'DELETED', 'EXPIRED', 'QUARANTINED'
    )),
    prompt TEXT NOT NULL,
    negative_prompt TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    steps INTEGER NOT NULL,
    cfg REAL NOT NULL DEFAULT 1.0,
    seed INTEGER NOT NULL,
    progress_pct INTEGER NOT NULL DEFAULT 0,
    comfy_prompt_id TEXT,
    output_path TEXT,
    thumb_path TEXT,
    input_path TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    expires_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_session ON jobs(session_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at ASC);

CREATE TABLE IF NOT EXISTS content_reports (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    resolution TEXT NOT NULL DEFAULT 'OPEN' CHECK (resolution IN ('OPEN', 'PURGED', 'DISMISSED')),
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_role TEXT NOT NULL,
    action TEXT NOT NULL,
    target_id TEXT,
    detail TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_conversations (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    owner_key TEXT NOT NULL DEFAULT 'admin',
    title TEXT NOT NULL DEFAULT 'New Chat',
    system_prompt TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chat_conv_session ON chat_conversations(session_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    owner_key TEXT NOT NULL DEFAULT 'admin',
    conversation_id TEXT REFERENCES chat_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    reasoning_content TEXT NOT NULL DEFAULT '',
    image_job_id TEXT,
    reasoning_enabled INTEGER NOT NULL DEFAULT 0,
    backend TEXT NOT NULL DEFAULT 'mock',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON chat_messages(session_id, id ASC);
