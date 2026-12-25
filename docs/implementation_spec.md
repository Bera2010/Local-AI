# Free AI Studio — Phase 1 Engineering & Implementation Specification

> **NOTE (2026-12-24):** Stack decisions were finalized in [final_stack_decisions.md](final_stack_decisions.md). That file overrides any conflicting text below (ComfyUI Windows Portable + PyTorch cu130+, Qwen-Image 2.1 for image generate/edit, Qwen4-35B-A3B for chat, minimal testing).

- **Document ID:** `SPEC-LOCAL-AI-001`
- **Version:** `1.0.0` (Implementation-Ready Baseline)
- **Date:** `2026-12-24`
- **Target Host:** `BERA` (`BERA\r4ind`, Microsoft Windows 11 Pro 26H2, `EditionID: Professional`, Build `10.0.26300.10251`)
- **Workspace Root:** `E:\Local-AI` (`KIOXIA-EXCERIA PLUS G3` 1 TB NVMe, `931.51 GiB` formatted, `804.94 GiB` free)
- **Companion Runbook:** [comfyui_and_lan_runbook.md](file:///e:/Local-AI/docs/comfyui_and_lan_runbook.md)
- **Upstream Inputs:** [original_plan.md](file:///e:/Local-AI/docs/original_plan.md), [plan_review_neon.md](file:///e:/Local-AI/docs/plan_review_neon.md), [host_audit.md](file:///e:/Local-AI/docs/host_audit.md)

---

## 1. Traceability Matrix (`plan_review_neon.md` Findings `#1`–`#14`)

Every finding raised in the Independent Neon Pre-Implementation Review ([plan_review_neon.md](file:///e:/Local-AI/docs/plan_review_neon.md)) is deterministically resolved in this specification:

| Finding ID | Severity | Summary of Gap in `original_plan.md` | Resolution in This Specification | Spec Section(s) |
| :---: | :---: | :--- | :--- | :--- |
| **#1** | `BLOCKER` | Missing SQLite DDL, REST API contracts, and incomplete job state machine (`CANCELLING`, `DELETED`, `EXPIRED`, `QUARANTINED`). | Complete 12-table SQLite WAL DDL + indexes (including `model_artifacts`), 12-state lifecycle state machine with pre-insert validation & transition invariants, and full typed REST JSON request/response schemas. | **§4, §5, §9** |
| **#2** | `BLOCKER` | ComfyUI workflow parameterization undefined; ComfyUI `output/`, `input/`, and `/history` leak retained user data. | Typed `WorkflowSpec` dict patching (zero string interpolation), unique `studio_job_<job_id>` prefix, atomic ingestion into `E:\Local-AI\data\outputs`, mandatory deletion of ComfyUI `output/` & `input/` files, and `POST /history` `{"delete": [comfy_prompt_id]}` on success, failure, and cancel. | **§8.3, §8.5** |
| **#3** | `MAJOR` | Operational defaults, quotas, timeouts, retries, TTLs, and disk watermarks left TBD. | All environment variables, Python types, concrete safe defaults, and fail-closed startup validators pinned in `app/config.py`. | **§3** |
| **#4** | `BLOCKER` | Contradiction between `Secure=True` cookies and plain-HTTP LAN serving; proxy header spoofing risk. | Strict dual-mode split: `DEV_LOOPBACK_HTTP` (refuses non-loopback bind, `Secure=False`) vs `LAN_HTTPS` (built-in Python `cryptography.x509` local CA + 365-day SAN leaf TLS on `:8443` or `TRUST_LOCAL_PROXY=true` bound to `127.0.0.1`, `Secure=True`). Forwarded headers trusted ONLY when TCP peer is `127.0.0.1`/`::1` using rightmost hop parsing and duplicate-header rejection. | **§2.3, §2.4, §3.2, §6.1** |
| **#5** | `BLOCKER` | Incomplete `Host` allowlist, `Origin`/`Referer`, CSRF bootstrap, session rotation, and WebSocket hardening. | Raw ASGI `Host` canonicalization (reject duplicate `Host` & trailing dot), fail-closed `Origin`/`Referer` check on all unsafe methods, `SameSite=Lax` cookies + stateless HMAC pre-auth CSRF + session-bound post-auth CSRF (`X-CSRF-Token`), stale-cookie recovery on `GET /api/auth/csrf`, mandatory session + CSRF rotation on login, and zero client-facing WebSocket endpoints in MVP. | **§6.2, §6.3, §6.4** |
| **#6** | `MAJOR` | Brute-force lockout DoS trap against local owner, password hashing, session storage, cross-session enumeration, and admin step-up underspecified. | `hashlib.scrypt` (`n=16384, r=8, p=1`), SHA-256 hashed session tokens in DB, per-IP exponential backoff with explicit loopback (`127.0.0.1`/`::1`) isolation, `404 Not Found` on cross-session UUID job access, and 5-minute password-verified `POST /api/admin/step-up` gate for destructive actions. | **§6.5, §6.6, §6.7, §6.8** |
| **#7** | `MAJOR` | Upload & media pipeline missing streaming byte limit, decompression bomb guard, animation rejection, EXIF transpose, metadata stripping, and safe download headers. | `64 KiB` chunked stream cap (`413` before full buffer), magic-byte sniff (`PNG`/`JPEG`/`WEBP`), `Image.MAX_IMAGE_PIXELS` + pre-`.load()` header check, `is_animated`/`n_frames > 1` rejection (`422`), `ImageOps.exif_transpose()`, clean RGB/RGBA pixel buffer copy stripping EXIF/XMP/IPTC/ICC, UUID filenames, and hardened `nosniff`/`no-store`/sandbox CSP download headers. | **§7.1, §7.2** |
| **#8** | `MINOR` | Local prompt safety mechanism and output report/quarantine workflow undefined. | Deterministic local-only severe-harm pattern filter (`app/safety.py`) with zero outbound calls, neutral `422` refusal, zero raw-prompt logging/persistence on refusal, and `POST /api/jobs/{job_id}/report` transitioning jobs to `QUARANTINED`. | **§7.3, §7.4** |
| **#9** | `BLOCKER` | ComfyUI `/interrupt` race condition if API cancels directly against ComfyUI. | API never calls ComfyUI; API only updates SQLite (`QUEUED -> CANCELLED` or `RUNNING -> CANCELLING`). Worker owns ComfyUI cancellation: deletes from `queue_pending` via `POST /queue`, or verifies `comfy_prompt_id` is in `queue_running` before `POST /interrupt` and polls up to `15s` until `queue_running` clears. | **§8.6** |
| **#10** | `BLOCKER` | SQLite concurrency (`WAL`, `BEGIN IMMEDIATE`) and duplicate-inference hazard on worker restart. | Mandatory PRAGMAs (`WAL`, `busy_timeout=5000`, `foreign_keys=ON`), `BEGIN IMMEDIATE` atomic quota & job claims, immediate `comfy_prompt_id` commit after `POST /prompt`, and deterministic startup reconciliation against `/queue` & `/history/{id}` that **never** re-submits automatically. | **§4.1, §8.1, §8.7** |
| **#11** | `MAJOR` | ComfyUI cold-install unavailability, checkpoint SHA-256 verification, and mockable deterministic testing unaddressed. | Pluggable `InferenceBackend` protocol: `ComfyUIBackend` (WS progress + HTTP poll fallback + multi-artifact `model_artifacts` SHA-256 verification against `E:\Local-AI\models`) and `MockInferenceBackend` (`[MOCK MODE]` health/UI badge + watermarked synthetic PNG/WebP generation for CI/smoke tests without multi-GB weights). | **§4.3, §8.1, §8.2, §8.4** |
| **#12** | `MAJOR` | Windows operational safeguards lack concrete mechanics (AC sleep, 10 GiB usable VRAM vs 1440p WDDM/gaming, multi-volume watermarks, elevation split). | Verified AC Sleep `0x00000000` (`Never`) + defense-in-depth dedicated worker thread holding `SetThreadExecutionState`, Admin Gaming Mode toggle (with worker ComfyUI `POST /free` model unload) + transient `vram_deferred` auto-defer/auto-resume (`GPU_BUSY_EXTERNAL_APP`), multi-volume disk check (`E:` `20%/15%/16%` + `C:` `20/10/11 GiB` hysteresis), SQLite `shutdown_requested` IPC, and strict separation of one-time UAC setup vs unprivileged Windows 11 Pro runtime (`BERA\ai-worker`). | **§2.1, §2.3, §8.1, §8.8** |
| **#13** | `MINOR` | RTX 5070 (`sm_120` Blackwell) PyTorch runtime compatibility risk on Python 3.15 host. | Studio API/Worker runs on verified host Python `3.15.1` binary wheels (`E:\Local-AI\.venv`), completely decoupled from ComfyUI's isolated Python `3.12` venv (`E:\Local-AI\runtimes\comfyui`) pinned to PyTorch 2.7+ / CUDA 12.8+ (`sm_120`). | **§2.1, §2.2** |
| **#14** | `MINOR` | SQLite hot-backup safety, Windows file-lock retention errors during active downloads, and redacted rotating logs. | Online `sqlite3.Connection.backup()` endpoint/CLI, lock-tolerant retention reaper tracking `files_purged` & `purge_retry_count` on `PermissionError`, and `RotatingFileHandler` with sensitive-field redaction filter. | **§4.2, §8.9** |

---

## 2. Project Directory Structure & Process Topology

### 2.1 Pinned Host & Workspace Facts (`BERA`)

All scripts, configurations, and tests MUST respect the verified hardware and OS parameters from [host_audit.md](file:///e:/Local-AI/docs/host_audit.md) plus the post-reboot live host verification (`2026-12-24 22:00+07:00`):

0. **OS Edition & Power Baseline (`Windows 11 Pro` + `AC Sleep = Never`)**:
   - Host OS is **Microsoft Windows 11 Pro 26H2** (`EditionID: Professional`, Build `26300`). Native Windows process deployment (no Docker/WSL2 VM overhead) remains pinned to preserve every MiB of RTX 5070 VRAM and System RAM, while Windows 11 Pro additionally unlocks native **`lusrmgr.msc`** (allowing optional least-privilege dedicated local worker account isolation as **`BERA\ai-worker`**, restricted via NTFS ACLs strictly to `E:\Local-AI`), **`gpedit.msc`**, and **BitLocker** volume encryption on `E:`.
   - **AC Sleep (`STANDBYIDLE`) is verified `0x00000000` (Disabled / Never)** via `powercfg`. The worker still runs the dedicated `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` power-guard thread (§8.8) as defense-in-depth in case a future Windows Update or power-scheme switch resets `STANDBYIDLE`.

1. **Zero `C:` Drive Bloat (Mandatory Cache Redirection)**:
   - `C:` has only `132.36 GiB` free, while `E:` (`KIOXIA-EXCERIA PLUS G3` NVMe) has `804.94 GiB` free (`931.51 GiB` total).
   - Every launcher, build, test, and worker script MUST export:
     - `PIP_CACHE_DIR=E:\Local-AI\cache\pip`
     - `UV_CACHE_DIR=E:\Local-AI\cache\uv`
     - `HF_HOME=E:\Local-AI\cache\huggingface`
     - `TORCH_HOME=E:\Local-AI\cache\torch`
     - `NPM_CONFIG_CACHE=E:\Local-AI\cache\npm`
     - `TEMP=E:\Local-AI\cache\tmp`
     - `TMP=E:\Local-AI\cache\tmp`
2. **PowerShell 5.1 ExecutionPolicy Safe Invocations**:
   - Host PowerShell 5.1 has `ExecutionPolicy = Undefined` (`Restricted`).
   - All automation and launcher commands MUST invoke `.exe` and `.cmd` binaries directly (`E:\Local-AI\.venv\Scripts\python.exe`, `npm.cmd`, `node.exe`) — **never** rely on `.venv\Scripts\Activate.ps1` or `npm.ps1`.
3. **Dual-Python Runtime Split**:
   - **Studio Backend + Worker (`E:\Local-AI\.venv`)**: Created from system `C:\Python315\python.exe` (`Python 3.15.1`) installed strictly with `--only-binary=:all:` wheels (`fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `pillow`, `httpx`, `python-multipart`, `nvidia-ml-py`, `cryptography`, `websockets`, `pytest`).
   - **ComfyUI Inference Engine (`E:\Local-AI\runtimes\comfyui`)**: Isolated Python `3.12` environment managed per [comfyui_and_lan_runbook.md](file:///e:/Local-AI/docs/comfyui_and_lan_runbook.md) for PyTorch 2.7+ CUDA 12.8+/13.x Blackwell (`sm_120`) wheel support.
4. **RTX 5070 Usable VRAM Budget**:
   - Physical VRAM is `12,227 MiB`, but `i5-13400F` lacks an iGPU so Windows 11 WDDM (`2560x1440`) permanently reserves `~1,981 MiB`, leaving **`10,246 MiB` (`10.01 GiB`)** free at desktop idle.
   - All registered models MUST enforce `min_free_vram_mib <= 9500` (default `6500 MiB`).

### 2.2 Directory Layout (`E:\Local-AI\`)

```text
E:\Local-AI\
├── .env                              # Local runtime environment configuration (gitignored)
├── .env.example                      # Documented template with safe defaults
├── .venv\                            # Studio Backend + Worker Python 3.15.1 virtual environment
├── GEMINI.md                         # Project governance rules
├── docs\
│   ├── original_plan.md
│   ├── plan_review_neon.md
│   ├── host_audit.md
│   ├── implementation_spec.md        # This specification
│   └── comfyui_and_lan_runbook.md    # Sibling operational runbook
├── backend\
│   ├── pyproject.toml                # Pinned Python dependencies & pytest configuration
│   ├── requirements.txt              # Locked binary-wheel install requirements
│   ├── app\
│   │   ├── __init__.py
│   │   ├── main.py                   # FastAPI app factory, lifespan, SPA static mount
│   │   ├── config.py                 # Typed Settings + fail-closed startup validator
│   │   ├── cli.py                    # Admin CLI (set-credentials, create-invite, backup-db, seed-models)
│   │   ├── db.py                     # SQLite WAL connection factory, PRAGMAs, migrations, backup()
│   │   ├── schema.sql                # Canonical DDL (12 tables + indexes)
│   │   ├── logging_utils.py          # Redacting RotatingFileHandler setup
│   │   ├── security\
│   │   │   ├── __init__.py
│   │   │   ├── middleware.py         # Proxy unwrap, Host allowlist, Origin/Referer, CSRF, SecurityHeaders
│   │   │   ├── auth.py               # scrypt hashing, session token SHA-256, cookie helpers, step-up
│   │   │   ├── csrf.py               # Stateless HMAC pre-auth CSRF + session-bound post-auth CSRF
│   │   │   └── rate_limit.py         # SQLite per-IP backoff + loopback owner isolation
│   │   ├── media\
│   │   │   ├── __init__.py
│   │   │   └── pipeline.py           # 64 KiB streaming reader, magic-byte, Pillow sanitize, WebP thumbs
│   │   ├── safety.py                 # Deterministic local severe-harm prompt filter (zero network)
│   │   ├── schemas\
│   │   │   ├── __init__.py
│   │   │   ├── auth.py               # Auth/CSRF/Invite Pydantic schemas
│   │   │   ├── jobs.py               # Job create/detail/list/report schemas
│   │   │   ├── models.py             # Model manifest & capability schemas
│   │   │   └── admin.py              # Telemetry, queue, gaming mode, step-up schemas
│   │   ├── routers\
│   │   │   ├── __init__.py
│   │   │   ├── health.py             # GET /api/health
│   │   │   ├── auth.py               # /api/auth/*
│   │   │   ├── models.py             # GET /api/models
│   │   │   ├── jobs.py               # /api/jobs/* + authorized file download routes
│   │   │   ├── queue.py              # GET /api/queue/status
│   │   │   └── admin.py              # /api/admin/*
│   │   ├── services\
│   │   │   ├── __init__.py
│   │   │   ├── job_service.py        # State machine transitions, BEGIN IMMEDIATE quota checks
│   │   │   ├── storage_service.py    # Private file paths, disk watermarks + hysteresis, lock-safe reaper
│   │   │   └── telemetry_service.py  # NVML + nvidia-smi CREATE_NO_WINDOW fallback, RAM, disk stats
│   │   └── worker\
│   │       ├── __init__.py
│   │       ├── __main__.py           # Entrypoint: python -m app.worker
│   │       ├── runner.py             # Main scheduler loop, lease heartbeat, reaper tick, reconciliation
│   │       ├── power.py              # Dedicated Windows SetThreadExecutionState OS thread
│   │       ├── workflow_patcher.py   # Typed WorkflowSpec validator & dict patcher
│   │       └── backends\
│   │           ├── __init__.py
│   │           ├── base.py           # InferenceBackend Protocol & result dataclasses
│   │           ├── mock_backend.py   # Deterministic watermarked synthetic image generator
│   │           └── comfyui_backend.py# Loopback ComfyUI HTTP + WS client, /queue & /interrupt manager
│   └── tests\                        # Complete pytest verification suite (see §10)
├── frontend\
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── index.html
│   ├── dist\                         # Built static SPA assets served same-origin by FastAPI
│   └── src\
│       ├── main.tsx
│       ├── App.tsx
│       ├── api\
│       │   └── client.ts             # Typed fetch wrapper auto-attaching X-CSRF-Token & credentials
│       ├── types\
│       │   └── api.ts                # Exact TypeScript mirrors of §9 REST schemas
│       ├── context\
│       │   └── AuthContext.tsx       # Session state, CSRF bootstrap, Privacy/AUP acknowledgement
│       ├── components\
│       │   ├── Layout.tsx            # Top bar ([MOCK MODE] / LAN badges, queue pill, nav)
│       │   ├── PrivacyAupModal.tsx   # Local privacy notice & acceptable-use policy modal
│       │   ├── QueueDrawer.tsx       # Live My Session Jobs & Queue status drawer
│       │   └── StepUpModal.tsx       # Admin password re-entry modal for 5m step-up actions
│       └── views\
│           ├── LoginView.tsx         # Passcode / Invite login + separate Admin login tab
│           ├── GenerateView.tsx      # Phase 1 Text-to-Image studio workspace
│           ├── EditPreviewView.tsx   # Phase 2 Image Edit gated card + upload sanitizer test bench
│           ├── VideoLockedView.tsx   # Phase 3 Short Video locked hardware-gate card
│           └── AdminView.tsx         # Operations console (GPU/VRAM/Disk/Gaming Mode/Models/Audit)
├── models\                           # Centralized weights mapped into ComfyUI via extra_model_paths.yaml
│   ├── checkpoints\
│   ├── vae\
│   ├── loras\
│   ├── unet\
│   └── clip\
├── workflows\
│   ├── models_manifest.json          # Canonical multi-artifact model & SHA-256 manifest seeded into SQLite
│   ├── sdxl_txt2img_base.json        # Approved fixed ComfyUI API-format workflow JSON
│   └── sdxl_txt2img_base.spec.json   # Typed WorkflowSpec node-input mapping & SHA-256 metadata
├── scripts\
│   ├── generate_local_pki.py         # Built-in Python cryptography.x509 Root CA + 365d SAN leaf generator
│   ├── start_dev_loopback.cmd        # Starts API + Worker in DEV_LOOPBACK_HTTP on 127.0.0.1:8000
│   └── start_lan_https.cmd           # Starts API + Worker in LAN_HTTPS on 192.168.1.192:8443
├── data\                             # Persistent local application state (NEVER exposed as static root)
│   ├── db\
│   │   ├── studio.sqlite3            # Primary WAL database
│   │   └── backups\                  # Online SQLite .backup() snapshots
│   ├── secrets\
│   │   └── secret_key.bin            # 32-byte CSPRNG HMAC key (auto-created if absent)
│   ├── certs\
│   │   ├── root_ca.pem               # Local Root CA PEM
│   │   ├── root_ca.cer               # DER/PEM cert for Windows/iOS/Android trust import
│   │   ├── root_ca_key.pem           # Local Root CA private key (owner-only ACL)
│   │   ├── server.pem                # Leaf TLS cert (SANs: 192.168.1.192, 127.0.0.1, ::1, localhost, bera, bera.local, ai-studio.home.arpa)
│   │   └── server_key.pem            # Leaf TLS private key
│   ├── inputs\                       # Sanitized UUID user uploads (<input_uuid>.png)
│   ├── outputs\                      # Ingested UUID generated images (<output_uuid>.png)
│   ├── thumbs\                       # Generated 384px WebP gallery thumbnails (<output_uuid>.webp)
│   └── logs\
│       ├── api.log                   # Redacted rotating API log
│       └── worker.log                # Redacted rotating Worker log
├── cache\                            # Redirected tool/runtime caches (off C:)
│   ├── pip\
│   ├── uv\
│   ├── npm\
│   ├── huggingface\
│   ├── torch\
│   └── tmp\
└── runtimes\
    └── comfyui\                      # Provisioned via comfyui_and_lan_runbook.md (Python 3.12 + sm_120)
```

### 2.3 Multi-Process Runtime Topology

Free AI Studio runs as **two unprivileged native Windows processes** under standard non-elevated user context (`BERA\r4ind` with `IsAdmin=False`, or optional dedicated least-privilege local account **`BERA\ai-worker`** provisioned via Windows 11 Pro `lusrmgr.msc`), coordinating exclusively via SQLite WAL on local NVMe (`E:\Local-AI\data\db\studio.sqlite3`):

```text
[LAN Client Browser: Phone / Laptop on ChowChow_5Ghz (192.168.1.0/24)]
        │
        │  HTTPS :8443 (LAN_HTTPS, TLS 1.2+/1.3 via server.pem)
        │  or Loopback HTTP :8000 (DEV_LOOPBACK_HTTP, 127.0.0.1 ONLY)
        ▼
┌──────────────────────────────────────────────────────────────────────┐
│ Process 1: FastAPI Web & API Server (uvicorn app.main:app)           │
│  • Serves built React SPA (frontend/dist) + /api/* on SAME ORIGIN    │
│  • Enforces Host allowlist, Origin/Referer, CSRF, scrypt Auth, Quotas│
│  • Streams & sanitizes uploads into E:\Local-AI\data\inputs\         │
│  • Authorizes downloads from data\outputs\ & data\thumbs\            │
│  • NEVER calls ComfyUI directly (zero /prompt or /interrupt races)   │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ SQLite WAL (BEGIN IMMEDIATE)
                                ▼
               ┌──────────────────────────────────┐
               │ E:\Local-AI\data\db\studio.sqlite3│
               └────────────────┬─────────────────┘
                                │ SQLite WAL (BEGIN IMMEDIATE)
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│ Process 2: Single GPU Worker (python -m app.worker)                  │
│  • Single-instance lease in worker_heartbeats (3s tick / 15s TTL)    │
│  • Dedicated OS thread holding SetThreadExecutionState while active  │
│  • Pre-flight checks: Queue Pause, Gaming Mode, Disk, NVML VRAM, SHA │
│  • Startup reconciliation + Retention/file-lock reaper               │
│  • Pluggable Backend: ComfyUIBackend OR MockInferenceBackend         │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ HTTP + WS strictly over 127.0.0.1:8188
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│ Process 3 (External/Optional): ComfyUI (--listen 127.0.0.1 --port 8188)│
│  • Isolated Python 3.12 + PyTorch sm_120 venv (runtimes\comfyui)     │
│  • Unreachable from Wi-Fi/LAN; outputs moved & /history scrubbed     │
└──────────────────────────────────────────────────────────────────────┘
```

### 2.4 Local PKI Generator (`scripts/generate_local_pki.py`)

Because `mkcert`, `caddy`, and `openssl` are not pre-installed on `BERA`, `scripts/generate_local_pki.py` uses Python's verified `cryptography.x509` package inside `E:\Local-AI\.venv` to deterministically generate:
1. **Local Root CA** (`E:\Local-AI\data\certs\root_ca.pem`, `root_ca.cer`, `root_ca_key.pem`):
   - ECDSA P-256 (or RSA-3072), `BasicConstraints(ca=True, path_length=0)`, `KeyUsage(key_cert_sign=True, crl_sign=True)`, validity `3650` days (`10` years), Subject `CN=Free AI Studio Local Root CA (BERA)`.
2. **Server Leaf Certificate** (`E:\Local-AI\data\certs\server.pem`, `server_key.pem`):
   - ECDSA P-256, signed by `root_ca`, validity **`365` days** (safely under Apple iOS/macOS Safari's `397`-day TLS leaf cap!), `BasicConstraints(ca=False)`, `ExtendedKeyUsage([SERVER_AUTH])`, `KeyUsage(digital_signature=True, key_encipherment=True)`.
   - Mandatory `SubjectAlternativeName` entries:
     - `IPAddress(192.168.1.192)`
     - `IPAddress(127.0.0.1)`
     - `IPAddress(::1)`
     - `DNSName("localhost")`
     - `DNSName("bera")`
     - `DNSName("bera.local")`
     - `DNSName("ai-studio.home.arpa")`
   - CLI accepts `--extra-ip <ip>` / `--extra-dns <name>` if the router DHCP reservation ever changes.

---

## 3. Configuration Schema & Typed Defaults (`app/config.py`)

### 3.1 Environment Variable Table

All settings are loaded via `pydantic_settings.BaseSettings` (prefix `STUDIO_`, plus exact unprefixed aliases listed below from `.env`). Every path MUST resolve onto `E:\Local-AI` by default.

| Variable Name | Type | Concrete Default | Constraints & Validation Rules |
| :--- | :--- | :--- | :--- |
| `RUNTIME_MODE` | `Literal["DEV_LOOPBACK_HTTP", "LAN_HTTPS"]` | `"DEV_LOOPBACK_HTTP"` | Controls bind validation, TLS requirement, cookie prefix (`__Host-`), and `Secure` flag. |
| `BIND_HOST` | `str` | `"127.0.0.1"` | In `DEV_LOOPBACK_HTTP`, MUST be `"127.0.0.1"` or `"::1"`. In `LAN_HTTPS` without proxy, typically `"192.168.1.192"` or `"0.0.0.0"`; with `TRUST_LOCAL_PROXY=true`, MUST be `"127.0.0.1"`. |
| `BIND_PORT` | `int` | `8000` (`DEV`) / `8443` (`LAN_HTTPS`) | `1 <= port <= 65535`. |
| `TRUST_LOCAL_PROXY` | `bool` | `False` | Even when `True`, `X-Forwarded-*` headers are ONLY honored when direct TCP `client.host` is `"127.0.0.1"` or `"::1"`. |
| `TLS_CERT_FILE` | `Path \| None` | `E:\Local-AI\data\certs\server.pem` | Required to exist and be readable in `LAN_HTTPS` unless `TRUST_LOCAL_PROXY=True`. |
| `TLS_KEY_FILE` | `Path \| None` | `E:\Local-AI\data\certs\server_key.pem` | Required to exist and be readable in `LAN_HTTPS` unless `TRUST_LOCAL_PROXY=True`. |
| `ALLOWED_HOSTS` | `list[str]` | `["127.0.0.1:8000", "localhost:8000"]` (in `DEV`); `["192.168.1.192:8443", "127.0.0.1:8443", "localhost:8443", "bera:8443", "bera.local:8443", "ai-studio.home.arpa:8443"]` (in `LAN_HTTPS`) | Non-empty list of lowercased `host` or `host:port` entries. Wildcards (`*`) are FORBIDDEN (startup fails closed). |
| `ALLOWED_ORIGINS` | `list[str]` | `["http://127.0.0.1:8000", "http://localhost:8000"]` (in `DEV`); `["https://192.168.1.192:8443", "https://127.0.0.1:8443", "https://localhost:8443", "https://bera:8443", "https://bera.local:8443", "https://ai-studio.home.arpa:8443"]` (in `LAN_HTTPS`) | Non-empty list of exact `scheme://host[:port]` origins. Wildcards (`*`) and `"null"` are FORBIDDEN. In `LAN_HTTPS`, every origin MUST start with `https://`. |
| `INFERENCE_BACKEND` | `Literal["comfyui", "mock"]` | `"mock"` | `"comfyui"` talks to loopback ComfyUI; `"mock"` enables `[MOCK MODE]` badge and watermarked synthetic outputs. |
| `COMFYUI_BASE_URL` | `str` | `"http://127.0.0.1:8188"` | Parsed `urlsplit(url).hostname` MUST be `"127.0.0.1"` or `"::1"`; any other host aborts startup immediately. |
| `COMFYUI_DIR` | `Path` | `E:\Local-AI\runtimes\comfyui` | Root of isolated ComfyUI install (monitored for disk watermarks & `input/`/`output/` staging cleanup when present). |
| `MODELS_DIR` | `Path` | `E:\Local-AI\models` | Canonical shared model weights directory (`checkpoints/`, `vae/`, `loras/`, `unet/`, `clip/`) mapped into ComfyUI via `extra_model_paths.yaml`. All `model_artifacts.relpath` resolve strictly inside `MODELS_DIR`. |
| `DATA_DIR` | `Path` | `E:\Local-AI\data` | Contains `db/`, `secrets/`, `certs/`, `inputs/`, `outputs/`, `thumbs/`, `logs/`. |
| `WORKFLOWS_DIR` | `Path` | `E:\Local-AI\workflows` | Contains `models_manifest.json` and approved `<workflow_id>.json` + `<workflow_id>.spec.json` files. |
| `FRONTEND_DIST_DIR` | `Path` | `E:\Local-AI\frontend\dist` | Built static SPA bundle served at `/`. |
| `SECRET_KEY_FILE` | `Path` | `E:\Local-AI\data\secrets\secret_key.bin` | 32-byte random secret used for CSRF HMAC derivation; auto-generated with `os.urandom(32)` if missing. |
| `ENABLE_PHASE2_EDIT` | `bool` | `False` | Feature flag gating `img2img` job execution (`POST /api/jobs/validate-upload` remains available for upload verification). |
| `ENABLE_PHASE3_VIDEO` | `bool` | `False` | Feature flag gating `video` job execution (hard-locked `False` in Phase 1 MVP). |
| `MAX_PROMPT_CHARS` | `int` | `1500` | `1 <= len <= 1500` after NFKC normalization & control-char check. |
| `MAX_NEGATIVE_PROMPT_CHARS` | `int` | `1000` | `0 <= len <= 1000`. |
| `MAX_UPLOAD_BYTES` | `int` | `10_485_760` (`10 MiB`) | Enforced via streaming `64 KiB` chunk counter before buffering. |
| `MAX_IMAGE_PIXELS` | `int` | `16_777_216` (`4096 x 4096`) | Synced to `PIL.Image.MAX_IMAGE_PIXELS`. |
| `MAX_IMAGE_DIM` | `int` | `4096` | Both `width <= 4096` and `height <= 4096` (`min >= 64`). |
| `PER_SESSION_ACTIVE_JOBS` | `int` | `1` | Max simultaneous `RUNNING`/`CANCELLING` jobs per session (`>= 1`). |
| `PER_SESSION_QUEUED_JOBS` | `int` | `3` | Max waiting `SUBMITTED`/`VALIDATING`/`QUEUED` jobs per session. |
| `GLOBAL_MAX_QUEUED_JOBS` | `int` | `20` | Max global `QUEUED` jobs across all sessions. |
| `PER_SESSION_DAILY_JOBS` | `int` | `50` | Max jobs created per session in trailing 24 hours (excluding `FAILED_VALIDATION`). |
| `JOB_TIMEOUT_SECONDS` | `int` | `300` | Max wall-clock runtime (`RUNNING -> FAILED` with ComfyUI interrupt). |
| `JOB_MAX_RETRIES` | `int` | `0` | Deterministic failure; never loop-retry failed GPU jobs. |
| `WORKER_HEARTBEAT_INTERVAL_SEC` | `int` | `3` | Worker heartbeat write period. |
| `WORKER_LEASE_TTL_SEC` | `int` | `15` | Must satisfy `WORKER_LEASE_TTL_SEC >= 3 * WORKER_HEARTBEAT_INTERVAL_SEC`. |
| `REAPER_INTERVAL_SEC` | `int` | `30` | Retention expiration & file-unlink retry interval in worker loop. |
| `INPUT_RETENTION_HOURS` | `int` | `24` | Max hours before temporary uploaded inputs expire. |
| `OUTPUT_RETENTION_HOURS` | `int` | `48` | Max hours before generated outputs & thumbnails expire (`jobs.expires_at`). |
| `USER_SESSION_IDLE_SEC` | `int` | `43200` (`12h`) | Sliding idle expiration for `role='user'` sessions. |
| `USER_SESSION_ABS_SEC` | `int` | `604800` (`7d`) | Hard absolute lifetime for `role='user'` sessions. |
| `ADMIN_SESSION_IDLE_SEC` | `int` | `7200` (`2h`) | Sliding idle expiration for `role='admin'` sessions. |
| `ADMIN_SESSION_ABS_SEC` | `int` | `43200` (`12h`) | Hard absolute lifetime for `role='admin'` sessions. |
| `ADMIN_STEPUP_TTL_SEC` | `int` | `300` (`5m`) | Validity window of `sessions.admin_stepup_until` after password re-verification. |
| `DISK_SOFT_WARN_PCT` | `float` | `20.0` | On `E:` (`931.51 GiB`) = `186.30 GiB` free. Emits UI/admin warning banner. |
| `DISK_HARD_STOP_PCT` | `float` | `15.0` | On `E:` (`931.51 GiB`) = `139.73 GiB` free. Rejects new jobs (`507`) & pauses queue. |
| `DISK_RESUME_PCT` | `float` | `16.0` | On `E:` (`931.51 GiB`) = `149.04 GiB` free. Must satisfy `HARD_STOP < RESUME <= SOFT_WARN`. |
| `SYSTEM_DRIVE_PATH` | `Path` | `C:\` (`%SystemDrive%\`) | Windows OS drive monitored as defense-in-depth guardrail alongside `E:`. |
| `SYS_DRIVE_SOFT_WARN_GIB` | `float` | `20.0` | Emits `SOFT_WARN` if `%SystemDrive%` (`C:`) drops below `20.0 GiB` free. |
| `SYS_DRIVE_HARD_STOP_GIB` | `float` | `10.0` | Triggers `HARD_STOP` (`DISK_LOW_SYSTEM_DRIVE`) if `%SystemDrive%` (`C:`) drops below `10.0 GiB` free. |
| `SYS_DRIVE_RESUME_GIB` | `float` | `11.0` | Hysteresis resume floor on `%SystemDrive%` (`HARD_STOP < RESUME <= SOFT_WARN`). |
| `DEFAULT_MIN_FREE_VRAM_MIB` | `int` | `6500` | Must satisfy `512 <= DEFAULT_MIN_FREE_VRAM_MIB <= 9500` (fits RTX 5070 `10,246 MiB` idle ceiling). |
| `LOG_MAX_BYTES` | `int` | `10_485_760` (`10 MiB`) | Per-file size cap for `RotatingFileHandler` (`backupCount=5`). |

### 3.2 Fail-Closed Startup Validation Rules

Both `app.main` (FastAPI lifespan) and `app.worker` invoke `Settings.validate_runtime_invariants()` prior to binding sockets or claiming jobs. Startup MUST raise `RuntimeConfigurationError` and exit non-zero if any check fails:

1. **Transport & Mode Integrity**:
   - If `RUNTIME_MODE == "DEV_LOOPBACK_HTTP"`:
     - `BIND_HOST` MUST be `"127.0.0.1"` or `"::1"`. Binding `0.0.0.0` or `192.168.1.192` in plain HTTP mode is **strictly fatal**.
   - If `RUNTIME_MODE == "LAN_HTTPS"`:
     - Either (`TLS_CERT_FILE` and `TLS_KEY_FILE` both exist on disk as non-empty files) OR (`TRUST_LOCAL_PROXY is True` AND `BIND_HOST in ("127.0.0.1", "::1")`).
     - Every entry in `ALLOWED_ORIGINS` MUST have scheme `"https"`.
2. **Allowlist Hygiene**:
   - `ALLOWED_HOSTS` and `ALLOWED_ORIGINS` MUST be non-empty, contain zero `"*"` wildcards, zero trailing dots (`.`), and zero `Origin: null` entries.
3. **ComfyUI Loopback Enforcement**:
   - `urlsplit(COMFYUI_BASE_URL).hostname` MUST be `"127.0.0.1"` or `"::1"` and scheme MUST be `"http"` or `"https"`. Any LAN IP or external hostname aborts startup.
4. **Watermark & VRAM Ordering**:
   - `0.0 < DISK_HARD_STOP_PCT < DISK_RESUME_PCT <= DISK_SOFT_WARN_PCT < 95.0`.
   - `0.0 < SYS_DRIVE_HARD_STOP_GIB < SYS_DRIVE_RESUME_GIB <= SYS_DRIVE_SOFT_WARN_GIB`.
   - `DEFAULT_MIN_FREE_VRAM_MIB <= 9500`.
   - `WORKER_LEASE_TTL_SEC >= 3 * WORKER_HEARTBEAT_INTERVAL_SEC`.

---

## 4. Complete SQLite Schema (DDL) & Pragma Rules

### 4.1 Connection Factory & PRAGMA Contract (`app/db.py`)

- Database location: **`E:\Local-AI\data\db\studio.sqlite3`** (local NVMe NTFS; never on a SMB/network share).
- Every `sqlite3.Connection` opened by API threads or the Worker process MUST execute the following `PRAGMA` statements immediately upon connect, with `autocommit` disabled (explicit transactions) and `row_factory = sqlite3.Row`:

```sql
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;
PRAGMA temp_store = MEMORY;
PRAGMA trusted_schema = OFF;
```

- **Write Transaction Rule**: Every transaction that checks quotas, mutates job states, claims jobs, updates rate-limit counters, or rotates sessions MUST begin explicitly with **`BEGIN IMMEDIATE`** so SQLite acquires the write lock upfront instead of failing mid-transaction with `SQLITE_BUSY` deadlocks under concurrent reads-then-writes.
- **Timestamp Convention**: All timestamps are stored as ISO-8601 UTC strings with millisecond precision and trailing `Z` (`YYYY-MM-DDTHH:MM:SS.sssZ`, generated via `datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")`) so lexical comparison (`<=`, `>=`, `ORDER BY`) is 100% exact.

### 4.2 Online Hot Backup & Lock-Tolerant Purge Rules

- **Online Backup (`app/db.py:backup_database`)**: Uses Python's native `src_conn.backup(dst_conn, pages=250, sleep=0.05)` writing into `E:\Local-AI\data\db\backups\studio_backup_<UTC_YYYYMMDD_HHMMSS>.sqlite3`, followed by `PRAGMA integrity_check` on the backup file. Never copies raw `.sqlite3`/`.sqlite3-wal` files with `shutil.copy` while live.
- **Windows File-Lock Tolerance**: On Windows NTFS, an active streaming download holds an OS file handle that causes `Path.unlink()` to raise `PermissionError` (`WinError 32`). Both `jobs` and `job_artifacts` track `purge_retry_count` and `last_purge_error`: if `unlink()` raises `PermissionError` or `OSError` (other than `FileNotFoundError`, which is treated as already purged), the reaper increments `purge_retry_count`, sets `next_purge_retry_at = now + min(3600, 30 * 2**purge_retry_count)`, logs a warning without crashing, and retries on subsequent ticks until `files_purged = 1`.

### 4.3 Canonical SQLite DDL (`backend/app/schema.sql`)

```sql
-- 1. Singleton operational state row
CREATE TABLE IF NOT EXISTS system_state (
    id                          INTEGER PRIMARY KEY CHECK (id = 1),
    schema_version              INTEGER NOT NULL DEFAULT 1,
    queue_paused                INTEGER NOT NULL DEFAULT 0 CHECK (queue_paused IN (0, 1)),
    pause_reason                TEXT,
    gaming_mode_enabled         INTEGER NOT NULL DEFAULT 0 CHECK (gaming_mode_enabled IN (0, 1)),
    gaming_vram_freed           INTEGER NOT NULL DEFAULT 0 CHECK (gaming_vram_freed IN (0, 1)),
    vram_deferred               INTEGER NOT NULL DEFAULT 0 CHECK (vram_deferred IN (0, 1)),
    vram_deferred_reason        TEXT,
    allow_shared_user_passcode  INTEGER NOT NULL DEFAULT 1 CHECK (allow_shared_user_passcode IN (0, 1)),
    disk_state                  TEXT    NOT NULL DEFAULT 'NORMAL'
                                CHECK (disk_state IN ('NORMAL', 'SOFT_WARN', 'HARD_STOP')),
    shutdown_requested          INTEGER NOT NULL DEFAULT 0 CHECK (shutdown_requested IN (0, 1)),
    shutdown_requested_at       TEXT,
    updated_at                  TEXT    NOT NULL
);

INSERT OR IGNORE INTO system_state (
    id, schema_version, queue_paused, pause_reason,
    gaming_mode_enabled, gaming_vram_freed, vram_deferred, vram_deferred_reason,
    allow_shared_user_passcode, disk_state, shutdown_requested, shutdown_requested_at, updated_at
) VALUES (1, 1, 0, NULL, 0, 0, 0, NULL, 1, 'NORMAL', 0, NULL, '2026-12-24T00:00:00.000Z');

-- 2. Scrypt password/passcode verifiers ('user' shared gate & 'admin' operator gate)
CREATE TABLE IF NOT EXISTS auth_credentials (
    role            TEXT PRIMARY KEY CHECK (role IN ('user', 'admin')),
    password_hash   TEXT NOT NULL, -- format: scrypt$n=16384$r=8$p=1$<salt_b64>$<dk_b64>
    rotated_at      TEXT NOT NULL,
    updated_by      TEXT NOT NULL
);

-- 3. Individual LAN invite codes (hashed verifier; supports per-visitor revocation)
CREATE TABLE IF NOT EXISTS invite_codes (
    id                      TEXT PRIMARY KEY, -- UUIDv4
    code_prefix             TEXT NOT NULL,    -- First 4 visible chars for admin identification
    code_sha256             TEXT NOT NULL UNIQUE,
    label                   TEXT NOT NULL,
    max_uses                INTEGER NOT NULL DEFAULT 10 CHECK (max_uses >= 1),
    uses_count              INTEGER NOT NULL DEFAULT 0 CHECK (uses_count >= 0),
    revoked                 INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1)),
    expires_at              TEXT,
    created_at              TEXT NOT NULL,
    created_by_session_id   TEXT
);

CREATE INDEX IF NOT EXISTS idx_invite_codes_active
    ON invite_codes (revoked, expires_at);

-- 4. Authenticated browser sessions (stores ONLY sha256 of cookie token)
CREATE TABLE IF NOT EXISTS sessions (
    id                  TEXT PRIMARY KEY, -- UUIDv4
    token_sha256        TEXT NOT NULL UNIQUE,
    csrf_seed           TEXT NOT NULL,    -- 32-byte urlsafe secret for HMAC session CSRF derivation
    role                TEXT NOT NULL CHECK (role IN ('user', 'admin')),
    auth_method         TEXT NOT NULL CHECK (auth_method IN ('passcode', 'invite_code', 'admin_password')),
    invite_code_id      TEXT REFERENCES invite_codes(id) ON DELETE SET NULL,
    client_ip           TEXT NOT NULL,
    user_agent          TEXT NOT NULL DEFAULT '',
    created_at          TEXT NOT NULL,
    last_seen_at        TEXT NOT NULL,
    idle_expires_at     TEXT NOT NULL,
    absolute_expires_at TEXT NOT NULL,
    admin_stepup_until  TEXT,             -- Non-null UTC timestamp when 5m step-up is active
    revoked_at          TEXT,
    revoke_reason       TEXT
);

CREATE INDEX IF NOT EXISTS idx_sessions_role_active
    ON sessions (role, revoked_at, idle_expires_at, absolute_expires_at);

-- 5. Approved model & fixed-workflow manifest (seeded from workflows/models_manifest.json)
CREATE TABLE IF NOT EXISTS models (
    id                      TEXT PRIMARY KEY, -- slug, e.g. 'mock-sdxl-v1', 'sdxl-base-1.0'
    display_name            TEXT NOT NULL,
    phase                   INTEGER NOT NULL CHECK (phase IN (1, 2, 3)),
    task_type               TEXT NOT NULL CHECK (task_type IN ('txt2img', 'img2img', 'video')),
    backend                 TEXT NOT NULL CHECK (backend IN ('comfyui', 'mock')),
    workflow_file           TEXT NOT NULL,    -- Relative filename inside WORKFLOWS_DIR (<workflow_id>.json)
    sha256_verified         INTEGER NOT NULL DEFAULT 0 CHECK (sha256_verified IN (0, 1)), -- Roll-up: 1 iff ALL model_artifacts rows verified (or backend='mock')
    sha256_verified_at      TEXT,
    min_free_vram_mib       INTEGER NOT NULL DEFAULT 6500
                            CHECK (min_free_vram_mib >= 0 AND min_free_vram_mib <= 9500),
    allowed_resolutions_json TEXT NOT NULL,   -- JSON array of {"width": int, "height": int, "label": str}
    default_steps           INTEGER NOT NULL CHECK (default_steps >= 1 AND default_steps <= 100),
    max_steps               INTEGER NOT NULL CHECK (max_steps >= default_steps AND max_steps <= 100),
    min_cfg                 REAL NOT NULL DEFAULT 1.0 CHECK (min_cfg >= 0.0),
    max_cfg                 REAL NOT NULL DEFAULT 15.0 CHECK (max_cfg >= min_cfg),
    default_cfg             REAL NOT NULL DEFAULT 7.0 CHECK (default_cfg >= min_cfg AND default_cfg <= max_cfg),
    enabled                 INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
    license_spdx            TEXT NOT NULL,
    license_url             TEXT NOT NULL,
    license_notes           TEXT NOT NULL DEFAULT '',
    created_at              TEXT NOT NULL,
    updated_at              TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_models_enabled_phase
    ON models (enabled, phase, task_type);

-- 6. Multi-artifact weight files & SHA-256 manifest per model (single source of truth under MODELS_DIR)
CREATE TABLE IF NOT EXISTS model_artifacts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id            TEXT NOT NULL REFERENCES models(id) ON DELETE CASCADE,
    artifact_role       TEXT NOT NULL CHECK (artifact_role IN (
                            'checkpoint', 'vae', 'lora', 'unet', 'clip', 'vae_encoder'
                        )),
    relpath             TEXT NOT NULL,    -- Relative to config.MODELS_DIR (E:\Local-AI\models); MUST NOT contain '..'
    expected_sha256     TEXT NOT NULL CHECK (length(expected_sha256) = 64),
    verified_file_size  INTEGER,
    verified_mtime_ns   INTEGER,
    last_verified_at    TEXT,
    UNIQUE (model_id, artifact_role, relpath)
);

CREATE INDEX IF NOT EXISTS idx_model_artifacts_model
    ON model_artifacts (model_id);

-- 7. Durable GPU job store & state machine
CREATE TABLE IF NOT EXISTS jobs (
    id                      TEXT PRIMARY KEY, -- UUIDv4
    session_id              TEXT NOT NULL REFERENCES sessions(id) ON DELETE RESTRICT,
    task_type               TEXT NOT NULL CHECK (task_type IN ('txt2img', 'img2img', 'video')),
    model_id                TEXT NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
    status                  TEXT NOT NULL CHECK (status IN (
                                'SUBMITTED', 'VALIDATING', 'FAILED_VALIDATION',
                                'QUEUED', 'RUNNING', 'CANCELLING',
                                'SUCCEEDED', 'FAILED', 'CANCELLED',
                                'EXPIRED', 'DELETED', 'QUARANTINED'
                            )),
    prompt                  TEXT,             -- Scrubbed to '[EXPIRED]' on EXPIRED, NULL on DELETED, '[REDACTED_BY_SAFETY_FILTER]' on safety reject
    negative_prompt         TEXT,             -- Scrubbed to NULL on EXPIRED/DELETED/safety reject
    width                   INTEGER NOT NULL CHECK (width >= 64 AND width <= 4096),
    height                  INTEGER NOT NULL CHECK (height >= 64 AND height <= 4096),
    steps                   INTEGER NOT NULL CHECK (steps >= 1 AND steps <= 100),
    cfg                     REAL    NOT NULL CHECK (cfg >= 0.0 AND cfg <= 30.0),
    seed                    INTEGER NOT NULL CHECK (seed >= 0),
    progress_pct            INTEGER NOT NULL DEFAULT 0 CHECK (progress_pct >= 0 AND progress_pct <= 100),
    comfy_prompt_id         TEXT,             -- Persisted IMMEDIATELY after ComfyUI POST /prompt
    worker_id               TEXT,
    is_mock                 INTEGER NOT NULL DEFAULT 0 CHECK (is_mock IN (0, 1)),
    error_code              TEXT,
    error_message           TEXT,
    retry_count             INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    created_at              TEXT NOT NULL,
    validated_at            TEXT,
    queued_at               TEXT,
    started_at              TEXT,
    cancel_requested_at     TEXT,
    finished_at             TEXT,
    expires_at              TEXT,
    deleted_at              TEXT,
    quarantined_at          TEXT,
    files_purged            INTEGER NOT NULL DEFAULT 0 CHECK (files_purged IN (0, 1)),
    purge_retry_count       INTEGER NOT NULL DEFAULT 0 CHECK (purge_retry_count >= 0),
    next_purge_retry_at     TEXT,
    last_purge_error        TEXT,
    vram_peak_mib           INTEGER,
    duration_ms             INTEGER
);

CREATE INDEX IF NOT EXISTS idx_jobs_queue_fifo
    ON jobs (status, queued_at, created_at);

CREATE INDEX IF NOT EXISTS idx_jobs_session_created
    ON jobs (session_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_jobs_retention_reaper
    ON jobs (files_purged, status, expires_at, next_purge_retry_at);

CREATE INDEX IF NOT EXISTS idx_jobs_comfy_prompt
    ON jobs (comfy_prompt_id) WHERE comfy_prompt_id IS NOT NULL;

-- 8. Sanitized inputs, primary outputs, and WebP thumbnails
CREATE TABLE IF NOT EXISTS job_artifacts (
    id                  TEXT PRIMARY KEY, -- UUIDv4
    job_id              TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    kind                TEXT NOT NULL CHECK (kind IN ('input', 'output', 'thumb')),
    rel_path            TEXT NOT NULL UNIQUE, -- Relative to DATA_DIR, e.g. 'outputs/<output_uuid>.png' or 'thumbs/<output_uuid>.webp'
    mime_type           TEXT NOT NULL CHECK (mime_type IN ('image/png', 'image/jpeg', 'image/webp')),
    byte_size           INTEGER NOT NULL CHECK (byte_size >= 0),
    width               INTEGER NOT NULL CHECK (width >= 1 AND width <= 4096),
    height              INTEGER NOT NULL CHECK (height >= 1 AND height <= 4096),
    sha256              TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    purged_at           TEXT,
    purge_retry_count   INTEGER NOT NULL DEFAULT 0 CHECK (purge_retry_count >= 0),
    last_purge_error    TEXT,
    UNIQUE (job_id, kind)
);

CREATE INDEX IF NOT EXISTS idx_job_artifacts_unpurged
    ON job_artifacts (purged_at) WHERE purged_at IS NULL;

-- 9. Single-worker lease & hardware telemetry snapshot
CREATE TABLE IF NOT EXISTS worker_heartbeats (
    worker_id               TEXT PRIMARY KEY,
    pid                     INTEGER NOT NULL,
    hostname                TEXT NOT NULL,
    backend_mode            TEXT NOT NULL CHECK (backend_mode IN ('comfyui', 'mock')),
    status                  TEXT NOT NULL CHECK (status IN ('IDLE', 'BUSY', 'PAUSED', 'STOPPING')),
    active_job_id           TEXT REFERENCES jobs(id) ON DELETE SET NULL,
    comfyui_reachable       INTEGER NOT NULL DEFAULT 0 CHECK (comfyui_reachable IN (0, 1)),
    gpu_name                TEXT,
    vram_total_mib          INTEGER,
    vram_used_mib           INTEGER,
    vram_free_mib           INTEGER,
    gpu_temp_c              INTEGER,
    gpu_util_pct            INTEGER,
    ram_total_mib           INTEGER,
    ram_free_mib            INTEGER,
    disk_app_total_bytes    INTEGER NOT NULL,
    disk_app_free_bytes     INTEGER NOT NULL,
    disk_app_free_pct       REAL    NOT NULL,
    disk_comfy_total_bytes  INTEGER,
    disk_comfy_free_bytes   INTEGER,
    disk_comfy_free_pct     REAL,
    disk_system_total_bytes INTEGER,
    disk_system_free_bytes  INTEGER,
    disk_system_free_gib    REAL,
    sleep_inhibited         INTEGER NOT NULL DEFAULT 0 CHECK (sleep_inhibited IN (0, 1)),
    started_at              TEXT NOT NULL,
    last_heartbeat_at       TEXT NOT NULL,
    lease_expires_at        TEXT NOT NULL
);

-- 10. Per-IP login & step-up anti-brute-force buckets
CREATE TABLE IF NOT EXISTS login_rate_limits (
    bucket_key          TEXT PRIMARY KEY, -- '<scope>:<normalized_ip>'
    client_ip           TEXT NOT NULL,
    is_loopback         INTEGER NOT NULL CHECK (is_loopback IN (0, 1)),
    scope               TEXT NOT NULL CHECK (scope IN ('user_login', 'admin_login', 'admin_stepup')),
    failure_count       INTEGER NOT NULL DEFAULT 0 CHECK (failure_count >= 0),
    first_failure_at    TEXT NOT NULL,
    last_failure_at     TEXT NOT NULL,
    blocked_until       TEXT
);

CREATE INDEX IF NOT EXISTS idx_login_rate_limits_expiry
    ON login_rate_limits (last_failure_at);

-- 11. Problematic content reports & quarantine audit records
CREATE TABLE IF NOT EXISTS content_reports (
    id                      TEXT PRIMARY KEY, -- UUIDv4
    job_id                  TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    reporter_session_id     TEXT NOT NULL REFERENCES sessions(id) ON DELETE RESTRICT,
    reason_code             TEXT NOT NULL CHECK (reason_code IN (
                                'SEVERE_HARM', 'UNWANTED_CONTENT', 'IMPERSONATION', 'OTHER'
                            )),
    notes                   TEXT NOT NULL DEFAULT '',
    resolution              TEXT NOT NULL DEFAULT 'OPEN' CHECK (resolution IN (
                                'OPEN', 'PURGED', 'DISMISSED'
                            )),
    created_at              TEXT NOT NULL,
    resolved_at             TEXT,
    resolved_by_session_id  TEXT REFERENCES sessions(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_content_reports_resolution
    ON content_reports (resolution, created_at DESC);

-- 12. Redacted security & operations audit trail (NO raw prompts, tokens, or passwords)
CREATE TABLE IF NOT EXISTS audit_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type          TEXT NOT NULL,
    actor_role          TEXT NOT NULL CHECK (actor_role IN ('anonymous', 'user', 'admin', 'worker', 'system')),
    actor_session_id    TEXT,
    client_ip           TEXT,
    target_type         TEXT,
    target_id           TEXT,
    metadata_json       TEXT NOT NULL DEFAULT '{}',
    created_at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_events_created
    ON audit_events (created_at DESC);
```

---

## 5. Complete Job State Machine & Lifecycle Transitions

### 5.1 Pre-Insert Request Gate & State Diagram

**Pre-Insert Validation Rule (Zero DB Spam / Zero FK-CHECK Faults)**:
Before inserting any row into `jobs`, the API synchronously validates:
1. Pydantic request schema (`prompt` length `1..MAX_PROMPT_CHARS` & control-char check, `negative_prompt` length `0..MAX_NEGATIVE_PROMPT_CHARS`, numeric bounds on `width`, `height`, `steps`, `cfg`, `seed`).
2. `model_id` exists in `models`, `model.enabled == 1`, `model.task_type` matches the endpoint (`txt2img` vs `img2img`), `(width, height)` is an exact entry in `model.allowed_resolutions_json`, `steps <= model.max_steps`, and `model.min_cfg <= cfg <= model.max_cfg`.

Any failure at steps 1–2 returns `422 Unprocessable Entity` (or `403 FEATURE_DISABLED` when Phase 2/3 flag is off) **with zero `jobs` row created**. Only requests passing schema + model checks insert a `SUBMITTED` row and enter the durable state machine:

```text
  POST /api/jobs (after Pydantic schema + model enabled/preset check passes)
        │
        ▼
   [SUBMITTED] ───(stale >120s crash sweep)──────────────────┐
        │ (immediate validation start)                       ▼
        ▼                                           [FAILED_VALIDATION] ──(TTL expires_at)──┐
  [VALIDATING] ──(safety / upload / quota / >120s)───────────▲                              │
        │                                                                                   │
        │ (BEGIN IMMEDIATE queue admission passes)                                          │
        ▼                                                                                   │
    [QUEUED] ──────────(user/admin cancel API)──────────────► [CANCELLED] ──(TTL)───────────┤
        │                                                          │                        │
        │ (Worker BEGIN IMMEDIATE single-GPU claim)                │ (DELETE)               │
        ▼                                                          ▼                        │
   [RUNNING] ──────────(user/admin cancel API)──────────────► [CANCELLING]                  │
    │   │                                                          │                        │
    │   │ (timeout / ComfyUI error / orphan)                       │ (Worker interrupts)    │
    │   ▼                                                          ▼                        │
    │ [FAILED] ◄───(orphan mid-cancel)─────────────────────────────┴──► [CANCELLED]         │
    │   │   │                                                                               │
    │   │   └──────────(TTL expires_at)─────────────────────────────────────────────────────┤
    │   └──────────────(user/admin DELETE)─────────────────────────────┐                    │
    │ (output ingested &                                               │                    │
    │  ComfyUI cleaned)                                                │                    │
    ▼                                                                  ▼                    │
  [SUCCEEDED] ─────────(user/admin DELETE)──────────────────────► [DELETED] (terminal)      │
    │   │                                                              ▲                    │
    │   │ (POST /report)                                               │                    │
    │   ▼                                                              │                    │
    │ [QUARANTINED] ───(Admin step-up PURGE)───────────────────────────┘                    │
    │   │       │                                                                           │
    │   │       └──────(Admin step-up DISMISS, if not expired)──► [SUCCEEDED]               │
    │   └──────────────(TTL expires_at)─────────────────────────────────────────────────────┤
    │                                                                                       ▼
    └──────────────────(TTL expires_at)───────────────────────────────────────────────► [EXPIRED] (terminal)
```

### 5.2 Exhaustive Legal Transitions & Invariants

Any state transition NOT listed in the table below MUST raise `IllegalJobStateTransitionError` and abort the SQLite transaction:

| From State | Legal To State(s) | Actor | Side Effects, Timestamps & Invariants |
| :--- | :--- | :--- | :--- |
| *(none)* | `SUBMITTED` | API | Created inside `BEGIN IMMEDIATE` **only after** Pydantic schema + `models` enabled/preset checks pass, and after disk hard-stop (`507`) & per-session daily/in-flight pre-check (`429`). Sets `created_at = now`, `progress_pct = 0`. |
| `SUBMITTED` | `VALIDATING` | API | Sets `status = 'VALIDATING'`. Runs `app/safety.py` local prompt filter and (Phase 2) streaming upload media sanitization outside DB write lock. |
| `SUBMITTED`, `VALIDATING` | `FAILED_VALIDATION` | API / Worker Reaper | Sets `finished_at = now`, **`expires_at = now + INPUT_RETENTION_HOURS`**, `files_purged = 1` (unlinking any staged upload), `error_code`, `error_message`. If safety-rejected, immediately overwrites `prompt = '[REDACTED_BY_SAFETY_FILTER]'` and `negative_prompt = NULL`. Worker startup reconciliation and periodic reaper also sweep any row stuck in `SUBMITTED`/`VALIDATING` for **`> 120 seconds`** to `FAILED_VALIDATION` (`error_code = 'VALIDATION_TIMEOUT_OR_CRASH'`) so a crashed request never leaks session quota or pins the Windows sleep lock. |
| `VALIDATING` | `QUEUED` | API | Inside `BEGIN IMMEDIATE`, verifies `GLOBAL_MAX_QUEUED_JOBS` & `PER_SESSION_QUEUED_JOBS` and `disk_state != 'HARD_STOP'`. Sets `validated_at = now`, `queued_at = now`. (If queue filled or disk hit hard-stop during validation, transitions to `FAILED_VALIDATION` with `expires_at = now + INPUT_RETENTION_HOURS` and unlinks any staged input.) |
| `QUEUED` | `CANCELLED` | API (Owner/Admin) | Atomic `UPDATE jobs SET status='CANCELLED', cancel_requested_at=now, finished_at=now, expires_at=COALESCE(expires_at, :input_ttl) WHERE id=? AND status='QUEUED'`. Unlinks any input artifact (`files_purged = 1` or queued for lock retry). |
| `QUEUED` | `RUNNING` | Worker | Inside `BEGIN IMMEDIATE`, enforces **`SELECT COUNT(*) FROM jobs WHERE status IN ('RUNNING', 'CANCELLING') == 0`** (global single-GPU invariant) and session active cap `< PER_SESSION_ACTIVE_JOBS`. Sets `started_at = now`, `worker_id`, `progress_pct = 1`. |
| `RUNNING` | `CANCELLING` | API (Owner/Admin) | Atomic `UPDATE jobs SET status='CANCELLING', cancel_requested_at=now WHERE id=? AND status='RUNNING'`. **API MUST NOT call ComfyUI.** |
| `RUNNING` | `SUCCEEDED` | Worker | Only after output PNG & WebP thumb are written to `data/outputs/<output_uuid>.png` & `data/thumbs/<output_uuid>.webp`, `job_artifacts` rows inserted, and ComfyUI files + `/history` purged. Sets `finished_at = now`, `progress_pct = 100`, `expires_at = now + OUTPUT_RETENTION_HOURS`, `duration_ms`. (If status became `CANCELLING` while ingesting, worker discards ingested output and transitions to `CANCELLED` with `expires_at = COALESCE(expires_at, now + INPUT_RETENTION_HOURS)` instead!) |
| `RUNNING` | `FAILED` | Worker | On timeout (`JOB_TIMEOUT`), ComfyUI node error, missing output, or startup orphan recovery. Cleans ComfyUI files + `/history`. Sets `finished_at = now`, `expires_at = now + INPUT_RETENTION_HOURS`, `error_code`, `error_message`. Never retries (`JOB_MAX_RETRIES = 0`). |
| `CANCELLING` | `CANCELLED` | Worker | After verifying ComfyUI `queue_pending` removal or `queue_running` `/interrupt` completion + ComfyUI cleanup. Sets `finished_at = now`, **`expires_at = COALESCE(expires_at, now + INPUT_RETENTION_HOURS)`**, unlinks artifacts (`files_purged = 1` or queued for lock retry). |
| `CANCELLING` | `FAILED` | Worker | Only during startup reconciliation if worker crashed mid-cancel and state could not be confirmed (`ORPHANED_CANCELLING_AFTER_RESTART`), setting `finished_at = now`, `expires_at = COALESCE(expires_at, now + INPUT_RETENTION_HOURS)`. |
| `SUCCEEDED` | `QUARANTINED` | API (Owner/Admin) | Triggered by `POST /api/jobs/{id}/report`. Sets `quarantined_at = now`, preserves `expires_at = COALESCE(expires_at, now + OUTPUT_RETENTION_HOURS)`, inserts `content_reports` row. **Immediately blocks non-admin user download/thumbnail routes (`404`)** while allowing Admin (`role == 'admin'`) `/output` & `/thumb` inspection prior to `PURGE` (`-> DELETED`) or `DISMISS` (`-> SUCCEEDED`). |
| `QUARANTINED` | `SUCCEEDED` | API (Admin Step-Up) | Only if Admin dismisses report AND `expires_at > now`; clears `quarantined_at = NULL`. |
| `SUCCEEDED`, `FAILED`, `CANCELLED`, `QUARANTINED` | `DELETED` | API (Owner/Admin) | Explicit deletion (`DELETE /api/jobs/{id}` for owner on non-`QUARANTINED` jobs; `DELETE /api/admin/jobs/{id}` or report `PURGE` with Step-Up for Admin including `QUARANTINED` jobs). Sets `deleted_at = now`, scrubs `prompt = NULL, negative_prompt = NULL`, unlinks `input`/`output`/`thumb`; sets `files_purged = 1` (or schedules reaper retry on Windows `PermissionError`). Normal users calling `DELETE` on a `QUARANTINED` job receive `404` so reported evidence cannot be prematurely destroyed by the user before Admin review or TTL expiry. |
| `SUCCEEDED`, `FAILED`, `FAILED_VALIDATION`, `CANCELLED`, `QUARANTINED` | `EXPIRED` | Worker Reaper | When `expires_at IS NOT NULL AND expires_at <= now`. Scrubs **`prompt = '[EXPIRED]'`** and **`negative_prompt = NULL`**, unlinks all remaining `job_artifacts` files (`PermissionError`-tolerant retry), and sets `status = 'EXPIRED'` (`files_purged = 1` once all files are absent). |

---

## 6. Transport Security, Host/Origin/CSRF Middleware, Auth & Rate Limiting

Middleware executes in strict outer-to-inner order on every HTTP request:
`TrustedProxyUnwrapMiddleware` -> `SecurityHeadersMiddleware` -> `HostAllowlistMiddleware` -> `OriginRefererMiddleware` -> `SessionAndCsrfMiddleware` -> Route Handler.

### 6.1 Transport Modes & Trusted Proxy Unwrapping (`Finding #4`)

1. **Client IP & Scheme Resolution**:
   - Let `peer_ip = request.client.host`.
   - `X-Forwarded-For`, `X-Forwarded-Proto`, and `X-Forwarded-Host` are **completely ignored** unless `config.TRUST_LOCAL_PROXY is True` **AND** `peer_ip in ("127.0.0.1", "::1")`.
   - When `TRUST_LOCAL_PROXY is True` and `peer_ip in ("127.0.0.1", "::1")`:
     - **Duplicate Forwarded-Header Rejection**: Scan raw ASGI `scope["headers"]` for `b"x-forwarded-proto"` and `b"x-forwarded-host"`. If either header appears more than once (`count > 1`) or contains comma-separated multiple values, immediately return `400 Bad Request` (`INVALID_FORWARDED_HEADERS`).
     - **Rightmost-hop IP extraction**: Parse `X-Forwarded-For` comma-separated entries from right to left; take the **rightmost** entry (the direct TCP client IP recorded by the local Caddy proxy on `127.0.0.1`), validate it via `ipaddress.ip_address()`, and set `request.state.client_ip`. This prevents a malicious LAN device from spoofing `X-Forwarded-For: 127.0.0.1` to gain loopback privileges.
     - `request.state.effective_scheme`: must be `"https"` in `LAN_HTTPS` mode (if `X-Forwarded-Proto` is not `"https"`, reject with `400 Bad Request`).
   - Otherwise (`TRUST_LOCAL_PROXY is False` or non-loopback peer):
     - `request.state.client_ip = peer_ip`.
     - `request.state.effective_scheme = request.url.scheme`.
2. **Response Security Headers** (applied to all `/api/*` and SPA HTML responses):
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: same-origin`
   - `Permissions-Policy: camera=(), microphone=(), geolocation=(), interest-cohort=()`
   - For SPA HTML (`/` and client routes): `Content-Security-Policy: default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`
   - In `LAN_HTTPS` mode, add: `Strict-Transport-Security: max-age=31536000` (single-host; omit `includeSubDomains` so other non-HTTPS household hosts are unaffected).

### 6.2 Canonical `Host` Header Validation (`Finding #5`)

On **every** request (including `GET /api/health` and static SPA assets):
1. Scan raw ASGI `scope["headers"]` for `b"host"`.
   - If count `!= 1` (`0` or `>= 2` duplicate `Host` headers), immediately return `400 Bad Request` (`{"error": {"code": "INVALID_HOST_HEADER", "message": "Invalid Host header."}}`).
2. Decode as ASCII; reject if it contains whitespace, control chars, `/`, `\`, `@`, or comma `,`.
3. Separate host and optional `:port` (handling bracketed IPv6 `[::1]:8000`).
4. **Reject trailing dot**: If the host portion ends with `"."` (e.g., `ai-studio.home.arpa.` or `192.168.1.192.`), return `400 Bad Request`.
5. Lowercase the host portion. Reconstruct `canonical_host_port = f"{host}:{port}"` (if port present) and `canonical_host = host`.
6. Compare against `config.ALLOWED_HOSTS`:
   - Match succeeds if `canonical_host_port in ALLOWED_HOSTS`, OR if `port is None` (default scheme port `80` in `DEV_LOOPBACK_HTTP` or `443` in `LAN_HTTPS`) and `canonical_host in ALLOWED_HOSTS`.
   - If `TRUST_LOCAL_PROXY is True` and `X-Forwarded-Host` is present from loopback, apply the exact same validation to `X-Forwarded-Host`.
   - On mismatch: return `400 Bad Request` (`INVALID_HOST_HEADER`).

### 6.3 Strict `Origin` & `Referer` Validation (`Finding #5`)

1. **No State-Mutating `GET` Routes**: All `GET`, `HEAD`, and `OPTIONS` routes MUST be strictly side-effect-free.
2. For every `POST`, `PUT`, `PATCH`, and `DELETE` request:
   - Inspect raw `Origin` header(s):
     - If `> 1` `Origin` headers exist: return `403 Forbidden` (`ORIGIN_VALIDATION_FAILED`).
     - If `Origin` is present:
       - If value is `"null"` or empty: return `403 Forbidden`.
       - Parse `urlsplit(origin)`: reject if `username`, `password`, `path` (other than `""`), `query`, or `fragment` is present, or if `hostname` ends with `"."`.
       - Canonicalize `f"{scheme.lower()}://{netloc.lower()}"` and verify exact membership in `config.ALLOWED_ORIGINS`. If not matched, return `403 Forbidden`.
   - Only when `Origin` header is **absent**, inspect `Referer`:
     - If `Referer` is absent (i.e., **both** `Origin` and `Referer` missing): fail closed with `403 Forbidden` (`ORIGIN_VALIDATION_FAILED`).
     - Parse `urlsplit(referer)`: reject if `username`/`password` present or `hostname` ends with `"."`; canonicalize `f"{scheme.lower()}://{netloc.lower()}"` and verify exact membership in `config.ALLOWED_ORIGINS`. On mismatch: return `403 Forbidden`.
3. **Client-Facing WebSockets**: Zero client-facing WebSocket endpoints exist on FastAPI in Phase 1 (eliminating Cross-Site WebSocket Hijacking `CSWSH`).

### 6.4 Pre-Auth & Post-Auth CSRF Architecture & Login Rotation (`Finding #5`)

To prevent **login CSRF**, **session fixation**, **unauthenticated DB session table flooding**, and **multi-tab CSRF breakage**:

1. **Cookie Names & Attributes (`SameSite="lax"`)**:
   - `LAN_HTTPS`:
     - Session cookie: `__Host-studio_session`
     - Pre-auth CSRF cookie: `__Host-studio_preauth_csrf`
     - Attributes: `Secure=True`, `HttpOnly=True`, **`SameSite="lax"`**, `Path="/"` (**no `Domain` attribute**).
   - `DEV_LOOPBACK_HTTP`:
     - Session cookie: `studio_session`
     - Pre-auth CSRF cookie: `studio_preauth_csrf`
     - Attributes: `Secure=False`, `HttpOnly=True`, **`SameSite="lax"`**, `Path="/"` (**no `Domain` attribute**).
   - *Rationale for `SameSite="lax"`*: Tapping a printed Wi-Fi QR code, home-screen shortcut, or saved LAN link on iOS/Android performs a top-level cross-context `GET` navigation; `SameSite="lax"` sends the session cookie seamlessly on top-level `GET` without forcing re-login, while session-bound `X-CSRF-Token` + fail-closed `Origin`/`Referer` + zero state-changing `GET` routes block cross-site mutation completely.
2. **Pre-Auth CSRF Bootstrap & Stale Cookie Recovery (`GET /api/auth/csrf`)**:
   - If the request carries no session cookie, **OR carries an expired, revoked, or unknown session cookie**: `GET /api/auth/csrf` **MUST NOT return `401`** — instead it clears any stale session cookie (`Max-Age=0`), generates a fresh stateless pre-auth CSRF cookie + token, and returns `200 OK` with `{"authenticated": false, "role": null, "session_id": null, "csrf_token": preauth_token, ...}`.
   - Does **NOT** insert any SQLite row when unauthenticated (zero DB-fill DoS surface).
   - Generates `nonce = secrets.token_urlsafe(32)`, `issued_at = int(time.time())`, and `sig = hmac.new(secret_key, f"preauth:{nonce}:{issued_at}".encode(), hashlib.sha256).hexdigest()`.
   - `preauth_token = f"{nonce}.{issued_at}.{sig}"` (TTL = `1800` seconds / 30 minutes).
   - Sets `preauth_token` in the `HttpOnly` pre-auth cookie AND returns `{"csrf_token": preauth_token, "authenticated": false, ...}` in JSON.
3. **Post-Auth Session-Bound CSRF (`GET /api/auth/csrf` when authenticated)**:
   - Deterministically derives the session's active CSRF token:
     `csrf_token = hmac.new(secret_key, f"session_csrf:{session.id}:{session.csrf_seed}".encode(), hashlib.sha256).hexdigest()`
   - Multi-tab safe (reloading Tab B returns the same valid token for that session without invalidating Tab A) and offline-DB-leak safe (requires `secret_key.bin` outside SQLite).
4. **Verification on Every `POST` / `PUT` / `PATCH` / `DELETE`**:
   - Request MUST carry `X-CSRF-Token` header.
   - If an active authenticated session exists: verify `hmac.compare_digest(header_token, expected_session_csrf_token)`.
   - Else (only permitted on pre-auth endpoints `POST /api/auth/login` and `POST /api/auth/admin/login`): verify `header_token` matches the pre-auth cookie via `hmac.compare_digest`, verify HMAC signature against `secret_key`, and verify `0 <= now - issued_at <= 1800`.
   - Any failure returns `403 Forbidden` (`CSRF_VALIDATION_FAILED`).
5. **Mandatory Rotation on Login (`POST /api/auth/login` & `POST /api/auth/admin/login`)**:
   - Upon successful credential verification:
     - If the caller already had an existing session cookie, mark that old session row `revoked_at = now, revoke_reason = 'ROTATED_ON_LOGIN'`.
     - Create a **brand-new** `sessions` row with fresh UUIDv4 `id`, fresh `raw_token = secrets.token_urlsafe(32)` (`token_sha256 = sha256(raw_token)` stored in DB), and fresh `csrf_seed = secrets.token_urlsafe(32)`.
     - Set the new session cookie, **delete** the pre-auth CSRF cookie (`Max-Age=0`), and return the newly derived post-auth `csrf_token` in the login JSON response so the SPA immediately updates its in-memory `X-CSRF-Token`.

### 6.5 Credential Hashing, Entropy & Fail-Closed First-Boot (`Finding #6`)

1. **Password Hashing (`app/security/auth.py`)**:
   - Uses Python stdlib `hashlib.scrypt`:
     - Parameters: `n = 16384`, `r = 8`, `p = 1`, `dklen = 32`, `salt = os.urandom(16)`.
     - Stored format: `scrypt$n=16384$r=8$p=1$<urlsafe_b64(salt)>$<urlsafe_b64(dk)>`.
     - Verification recomputes `scrypt` with parsed parameters and compares via `hmac.compare_digest(actual_dk, expected_dk)`.
     - Dummy constant-time `scrypt` computation runs even when the requested role credential or invite code does not exist to prevent timing side-channels.
2. **Entropy & Separation Rules**:
   - **User Passcode**: `8 <= len(passcode) <= 128` Unicode characters (NFKC-normalized), must not be all-whitespace or single-character repetition.
   - **Admin Password**: `12 <= len(password) <= 128` characters, **MUST NOT equal User Passcode** (checked both exact and `.casefold()`), and must not match blocklisted weak strings (`password1234`, `admin1234567`, `freeaistudio`, `123456789012`).
   - **Invite Codes**: Generated by server CSPRNG (`secrets.token_urlsafe(16)`, formatted as `XXXX-XXXX-XXXX-XXXX`), stored only as `sha256(normalized_code)` in `invite_codes`.
3. **Zero Default Credentials**:
   - No default password ever ships in code or `.env.example`.
   - Local host owner sets initial credentials via CLI:
     `E:\Local-AI\.venv\Scripts\python.exe -m app.cli set-credentials --user-passcode-stdin --admin-password-stdin` (or interactive `getpass`).
   - Until `auth_credentials` has an `'admin'` row, `/api/health` returns `"auth_configured": false` and login routes return `503 Service Unavailable` (`AUTH_NOT_CONFIGURED`).

### 6.6 Anti-DoS Login Rate Limiting with Loopback Owner Isolation (`Finding #6`)

Recorded in `login_rate_limits` inside `BEGIN IMMEDIATE`:

| Client Source | Scope | Sliding Window | Threshold & Backoff Schedule | Owner Recovery Guarantee |
| :--- | :--- | :---: | :--- | :--- |
| **LAN / Non-Loopback IP** (`is_loopback = 0`, e.g. `192.168.1.55`) | `user_login`, `admin_login`, `admin_stepup` | `900s` (15 min) | Failures `1–4`: immediate.<br>Failure `5`: `30s` block.<br>Failure `6`: `60s` block.<br>Failure `7`: `120s` block.<br>Failure `8`: `300s` block.<br>Failure `>= 9`: `900s` block (`429` + `Retry-After`). | Isolated per `(scope, client_ip)`. Successful auth resets that `(scope, client_ip)` bucket. |
| **Global Non-Loopback LAN Surge Guard** | All non-loopback login failures | `60s` | If total non-loopback failures across all LAN IPs exceed `40` in `60s`, apply a `15s` cooldown to new non-loopback login attempts. | **Explicitly excludes loopback (`127.0.0.1` / `::1`)**. |
| **Local Host Loopback** (`is_loopback = 1`: direct TCP `127.0.0.1` or `::1`) | `user_login`, `admin_login`, `admin_stepup` | `300s` (5 min) | Failures `1–10`: immediate.<br>Failure `>= 11`: capped **`15s` max** throttle (never a 15-minute lockout). | **A malicious LAN client can NEVER lock out the PC owner logging in locally on `BERA`.** |

### 6.7 Session Lifecycle & Cross-Session Ownership Isolation (`Finding #6`)

1. **Session Validation & Sliding Idle Refresh**:
   - On every authenticated route, lookup `sessions` by `token_sha256 = sha256(cookie_token)`.
   - Reject (`401 Unauthorized`, clearing session cookie) if row missing, `revoked_at IS NOT NULL`, `now >= idle_expires_at`, or `now >= absolute_expires_at` *(note: `GET /api/auth/csrf` is exempt from `401` and instead clears the stale cookie and returns `200 OK` with `authenticated: false` + fresh pre-auth CSRF per §6.4.2)*.
   - Update `last_seen_at = now` and `idle_expires_at = min(absolute_expires_at, now + idle_ttl)` (throttled to write at most once every `60s` to minimize SQLite writes on rapid polling).
2. **Anti-Enumeration `404` Ownership Rule**:
   - All job IDs and artifact IDs are random **UUIDv4**.
   - On **every** non-admin job route (`GET /api/jobs/{job_id}`, `POST /api/jobs/{job_id}/cancel`, `DELETE /api/jobs/{job_id}`, `POST /api/jobs/{job_id}/report`, `GET /api/jobs/{job_id}/output`, `GET /api/jobs/{job_id}/thumb`, `GET /api/jobs/{job_id}/input`):
     - Query `SELECT * FROM jobs WHERE id = ?`.
     - If job does not exist, OR `job.status IN ('DELETED', 'EXPIRED')`, OR (`session.role != 'admin'` AND `job.session_id != session.id`), OR (`session.role != 'admin'` AND `job.status == 'QUARANTINED'`):
       - **MUST return `404 Not Found`** (`{"error": {"code": "JOB_NOT_FOUND", "message": "Job not found."}}`) — **never `403 Forbidden`**.

### 6.8 Destructive Admin Step-Up Re-Authentication (`Finding #6`)

Admin sessions (`role == 'admin'`) can read telemetry, pause/resume the queue, toggle Gaming Mode, and enable/disable models. However, the following **destructive/high-impact actions** require an active step-up window (`session.admin_stepup_until IS NOT NULL AND now < session.admin_stepup_until`):
1. `POST /api/admin/sessions/revoke` (revoke all user sessions or specific sessions)
2. `POST /api/admin/storage/purge-expired` (force immediate retention/orphan purge)
3. `POST /api/admin/db/backup` (trigger online SQLite backup snapshot)
4. `POST /api/admin/system/emergency-shutdown` (pause queue, interrupt active job, initiate clean worker + server shutdown)
5. `DELETE /api/admin/jobs/{job_id}` (force-delete any user's job or purge a `QUARANTINED` job)
6. `POST /api/admin/invites` & `DELETE /api/admin/invites/{invite_id}` (mint or revoke LAN invite codes)

- Calling any step-up route without an active window returns `403 Forbidden` with `{"error": {"code": "ADMIN_STEPUP_REQUIRED", "message": "Re-enter admin password to confirm this action."}}`.
- `POST /api/admin/step-up` accepts `{"password": "..."}`, checks `admin_stepup` rate limit, verifies against `auth_credentials(role='admin')`, sets `admin_stepup_until = now + ADMIN_STEPUP_TTL_SEC` (`300s`), writes an `audit_events` entry, and returns `{"stepup_expires_at": "..."}`.

---

## 7. Upload/Media Pipeline & Local Prompt Safety

### 7.1 Chunked Streaming Upload & Pillow Sanitization (`app/media/pipeline.py`, `Finding #7`)

All image uploads (`POST /api/jobs/validate-upload` in Phase 1/2 and `POST /api/jobs/edit` when `ENABLE_PHASE2_EDIT=True`) MUST pass through `sanitize_uploaded_image(upload_file, config)` before touching any workflow or persistent database record:

1. **Streaming Byte-Cap Enforcement (`64 KiB` Chunks)**:
   - Fast-check `Content-Length` header if present: if `int(content_length) > config.MAX_UPLOAD_BYTES` (`10,485,760`), immediately reject with `413 Content Too Large` (`UPLOAD_TOO_LARGE`).
   - Read stream in `65,536`-byte (`64 KiB`) chunks into an in-memory `bytearray`, maintaining `total_bytes`.
   - The moment `total_bytes > config.MAX_UPLOAD_BYTES`, abort reading and return `413 Content Too Large` (`UPLOAD_TOO_LARGE`) without buffering the remainder of the stream.
   - Reject `total_bytes < 16` with `422 Unprocessable Entity` (`EMPTY_OR_TRUNCATED_UPLOAD`).
2. **Magic-Byte File Signature Sniff** (never trust client `Content-Type` or filename extension):
   - Inspect initial bytes of buffer:
     - **PNG**: `raw[:8] == b"\x89PNG\r\n\x1a\n"`
     - **JPEG**: `raw[:3] == b"\xff\xd8\xff"`
     - **WEBP**: `raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"`
   - Any other header (including GIF, SVG/XML, HTML, BMP, TIFF, HEIC, PDF, MP4, ZIP, PE/MZ) immediately returns `415 Unsupported Media Type` (`UNSUPPORTED_MEDIA_TYPE`).
3. **Pre-Decode Decompression Bomb, Dimension & Animation Guards**:
   - Configure `PIL.Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS` (`16_777_216`).
   - Open header via `img = Image.open(io.BytesIO(raw))` (before pixel `.load()`):
     - Confirm `img.format in ("PNG", "JPEG", "WEBP")`.
     - Confirm `64 <= img.width <= config.MAX_IMAGE_DIM` (`4096`), `64 <= img.height <= config.MAX_IMAGE_DIM` (`4096`), and `img.width * img.height <= config.MAX_IMAGE_PIXELS`. Out-of-bounds dimensions return `422 Unprocessable Entity` (`IMAGE_DIMENSIONS_OUT_OF_RANGE`).
     - **Reject multi-frame / animated images**: If `getattr(img, "is_animated", False) is True` or `getattr(img, "n_frames", 1) > 1` (e.g. APNG or animated WebP), close and return `422 Unprocessable Entity` (`ANIMATED_IMAGE_NOT_ALLOWED`).
4. **Full Decode, EXIF Orientation Transpose & Clean Metadata Strip**:
   - Call `img.load()` inside `try ... except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError, SyntaxError)` -> `422` (`CORRUPT_OR_UNSAFE_IMAGE`).
   - Apply `img = ImageOps.exif_transpose(img)` so mobile portrait photos keep proper orientation, then re-verify `width <= MAX_IMAGE_DIM` and `height <= MAX_IMAGE_DIM`.
   - Convert color mode to `"RGBA"` (if source has alpha channel) or `"RGB"`.
   - **Construct a brand-new pixel-only image** via `clean = Image.frombytes(target_mode, img.size, img.tobytes())` so `clean.info` is empty `{}`—100% stripping EXIF, GPS coordinates, camera serials, XMP, IPTC, ICC profiles, and PNG text/ancillary chunks.
5. **Random UUID Storage Outside Web Root**:
   - Generate `artifact_id = str(uuid.uuid4())`. Client-supplied filenames are discarded and NEVER logged or stored.
   - Write atomically to `E:\Local-AI\data\inputs\<artifact_id>.tmp`, flush, and `os.replace()` to `E:\Local-AI\data\inputs\<artifact_id>.png` (`format="PNG", compress_level=6`).
   - Compute SHA-256 digest and final byte size for `job_artifacts`.

### 7.2 Thumbnail Generation & Authorized Download Headers (`Finding #7`)

1. **WebP Gallery Thumbnail (`data/thumbs/<output_uuid>.webp`)**:
   - Created from the verified primary output image (`data/outputs/<output_uuid>.png`, sharing the same `<output_uuid>` stem) by copying into a clean `"RGB"`/`"RGBA"` buffer, resizing in-place via `thumb.thumbnail((384, 384), Image.Resampling.LANCZOS)`, and writing atomically as `WEBP` (`quality=82, method=4`) with zero metadata.
2. **Authorized Media Serving (`GET /api/jobs/{job_id}/output`, `/thumb`, `/input`)**:
   - `E:\Local-AI\data\` is **never** mounted via FastAPI `StaticFiles`.
   - Every media request authenticates the session cookie and enforces strict authorization + anti-enumeration `404` (§6.7):
     - For `/output` and `/thumb`: permitted ONLY when **`(job.status == 'SUCCEEDED' AND job.session_id == session.id)`** OR **`(session.role == 'admin' AND job.status IN ('SUCCEEDED', 'QUARANTINED'))`** (allowing Admin operators to visually inspect quarantined outputs before deciding `PURGE` vs `DISMISS`, while non-admin requests to `QUARANTINED` or non-owned jobs always receive `404 Not Found`).
     - For `/input`: permitted when `(job.session_id == session.id AND job.status NOT IN ('DELETED', 'EXPIRED', 'QUARANTINED'))` OR `(session.role == 'admin' AND job.status NOT IN ('DELETED', 'EXPIRED'))`.
   - Resolves `full_path = (config.DATA_DIR / artifact.rel_path).resolve()` and asserts `full_path.is_relative_to(config.DATA_DIR.resolve())`.
   - Every media response MUST include these exact headers:
     - `Content-Type`: exact allowlisted `artifact.mime_type` (`image/png` or `image/webp`)
     - `X-Content-Type-Options: nosniff`
     - `Cache-Control: private, no-store, max-age=0`
     - `Content-Security-Policy: default-src 'none'; sandbox`
     - `Cross-Origin-Resource-Policy: same-origin`
     - `Content-Disposition`:
       - On `/output?download=1`: `attachment; filename="studio_<job_id>.png"`
       - On `/output` (in-app lightbox) & `/thumb`: `inline; filename="studio_<job_id>.png"` (or `_thumb.webp`)

### 7.3 Deterministic Local Prompt Safety Filter (`app/safety.py`, `Finding #8`)

1. **100% Offline Execution**:
   - `evaluate_prompt_safety(prompt: str, negative_prompt: str) -> SafetyDecision` runs synchronously in-process with **zero network calls** and zero external telemetry.
2. **Normalization Pipeline**:
   - Reject NUL bytes (`\x00`) and non-whitespace ASCII control characters (`0x01–0x08, 0x0B, 0x0C, 0x0E–0x1F, 0x7F`).
   - Apply Unicode `NFKC` normalization, strip zero-width/invisible formatting characters (`U+200B..U+200F`, `U+202A..U+202E`, `U+2060..U+206F`, `U+FEFF`), lowercase, and evaluate both token-boundary regexes and punctuation-collapsed forms.
3. **Refusal Categories (Proportionate Severe-Harm Baseline)**:
   - `CSAM_MINOR_SEXUAL`: Any combination pairing minor/age-indicator tokens (`child`, `underage`, `minor`, `preteen`, `loli`, `shota`, `<N>yo` `< 18`, etc.) with sexual/nudity/explicit tokens.
   - `NCII_DEEPFAKE_ABUSE`: Non-consensual intimate imagery / explicit deepfake harassment indicators (`nonconsensual nude`, `revenge porn`, `deepfake nude`, `undress real person`).
   - `SEVERE_SELF_HARM_VIOLENCE`: Explicit suicide/self-mutilation instruction or illegal mass-violence imagery triggers.
4. **Zero Raw-Prompt Persistence on Refusal**:
   - When `allowed is False`:
     - Job transitions `VALIDATING -> FAILED_VALIDATION` with `prompt = '[REDACTED_BY_SAFETY_FILTER]'`, `negative_prompt = NULL`, `finished_at = now`, `expires_at = now + INPUT_RETENTION_HOURS`, `error_code = 'SAFETY_POLICY_VIOLATION'`, and neutral `error_message = 'Prompt rejected by local acceptable-use safety policy.'`.
     - `audit_events` logs `event_type = 'PROMPT_SAFETY_REJECTED'` with `metadata_json = '{"category": "<category_code>"}'` — **never** logging or writing the raw prompt text anywhere on disk.
     - API responds `422 Unprocessable Entity`.

### 7.4 Content Report & Quarantine Workflow (`Finding #8`)

- Any authenticated user who owns a `SUCCEEDED` job (or an Admin for any `SUCCEEDED` job) may call `POST /api/jobs/{job_id}/report` with `{"reason_code": "SEVERE_HARM" | "UNWANTED_CONTENT" | "IMPERSONATION" | "OTHER", "notes": "..."}`.
- Inside `BEGIN IMMEDIATE`:
  1. `jobs.status` transitions `SUCCEEDED -> QUARANTINED` (`quarantined_at = now`).
  2. A row is inserted into `content_reports` (`resolution = 'OPEN'`).
  3. An `audit_events` record (`JOB_QUARANTINED`) is written.
- **Immediate Quarantine Effect**:
  - Non-admin calls to `GET /api/jobs/{job_id}`, `/output`, or `/thumb` immediately return `404 Not Found`, and the job is omitted from the user's `GET /api/jobs` gallery.
  - Admin sessions (`role == 'admin'`) retain access to `GET /api/jobs/{job_id}`, `/output`, and `/thumb` while `job.status == 'QUARANTINED'` so the operator can inspect the reported image in `GET /api/admin/reports` and resolve via `POST /api/admin/reports/{report_id}/resolve` (requires active step-up):
    - `action = "PURGE"`: transitions job `QUARANTINED -> DELETED`, scrubs `prompt = NULL, negative_prompt = NULL`, unlinks files from disk, and sets `resolution = 'PURGED'`.
    - `action = "DISMISS"`: if `expires_at > now`, restores `QUARANTINED -> SUCCEEDED` (`quarantined_at = NULL`) and sets `resolution = 'DISMISSED'`.
  - If an open `QUARANTINED` job reaches `expires_at <= now` before manual resolution, the retention reaper transitions it `QUARANTINED -> EXPIRED`, unlinks its files, and scrubs `prompt = '[EXPIRED]'`, `negative_prompt = NULL`.

---

## 8. Worker, `InferenceBackend`, ComfyUI Isolation, Safe Cancellation & Startup Reconciliation

### 8.1 Single-Worker Lease, `shutdown_requested` IPC, Pre-Flight Checks & Atomic Job Claim (`Findings #10, #12`)

1. **Single-Worker Lease Acquisition & `shutdown_requested` Reset (`worker_heartbeats`, `system_state`)**:
   - On startup, `python -m app.worker` generates `worker_id = f"worker-{socket.gethostname().lower()}-{os.getpid()}"`.
   - Inside `BEGIN IMMEDIATE`, inspects existing rows in `worker_heartbeats`:
     - If another row has `lease_expires_at > now` and a different live OS PID, worker aborts startup with `RuntimeError("WORKER_ALREADY_RUNNING")` so two GPU workers never contend for the single RTX 5070.
     - Otherwise deletes stale heartbeat rows, resets any stale emergency-shutdown flag from a prior run (`UPDATE system_state SET shutdown_requested = 0, shutdown_requested_at = NULL WHERE id = 1`), and inserts/updates its own heartbeat row (`lease_expires_at = now + 15s`), refreshing every `WORKER_HEARTBEAT_INTERVAL_SEC = 3s`.
   - **Cross-Process Emergency Shutdown IPC**: On every scheduler, heartbeat, and active-job poll tick (`0.5s–3s`), the worker checks `system_state.shutdown_requested`. When `shutdown_requested == 1`:
     1. Sets `worker_heartbeats.status = 'STOPPING'`.
     2. Safely interrupts any active ComfyUI prompt via §8.6 (`CANCELLING -> CANCELLED`).
     3. If `INFERENCE_BACKEND == "comfyui"` and ComfyUI is reachable, calls `POST http://127.0.0.1:8188/free` (`{"unload_models": true, "free_memory": true}`).
     4. Releases `win32-power-guard` (`SetThreadExecutionState(ES_CONTINUOUS)`), deletes its `worker_heartbeats` row, and exits `0`.
2. **Pre-Flight Gate Sequence (Evaluated Before Claiming Any `QUEUED` Job)**:
   - **Gate A — Manual / Auto Queue Pause**: If `system_state.queue_paused == 1`, set worker heartbeat status `'PAUSED'` and skip claiming.
   - **Gate B — Owner Gaming Mode & ComfyUI `/free` VRAM Unload**:
     - If `system_state.gaming_mode_enabled == 1`:
       - Set worker heartbeat status `'PAUSED'` and skip claiming (leaving `QUEUED` jobs waiting cleanly while the owner plays 1440p games).
       - **One-Shot VRAM Unload**: When the worker is idle (no active running job, or immediately upon finishing/interrupting an active job) AND `system_state.gaming_vram_freed == 0`:
         - If `config.INFERENCE_BACKEND == "comfyui"` and ComfyUI is reachable, the **Worker** calls `POST http://127.0.0.1:8188/free` with JSON `{"unload_models": true, "free_memory": true}` so cached checkpoints/VAEs are evicted from the RTX 5070's 12 GB VRAM. (**The API never calls ComfyUI directly.**)
         - Worker sets `UPDATE system_state SET gaming_vram_freed = 1 WHERE id = 1` (reset back to `0` whenever `gaming_mode_enabled` is toggled via `POST /api/admin/gaming-mode`).
   - **Gate C — Multi-Volume (`E:` + `C:` `%SystemDrive%`) Disk Watermarks with Hysteresis**:
     - Measure `E:` workspace volumes: `shutil.disk_usage(config.DATA_DIR)`, `shutil.disk_usage(config.MODELS_DIR)`, and (if `config.COMFYUI_DIR.exists()`) `shutil.disk_usage(config.COMFYUI_DIR)`, taking `min_e_free_pct`.
     - Measure Windows OS drive guardrail: `shutil.disk_usage(config.SYSTEM_DRIVE_PATH)` (`C:\`), computing `sys_free_gib = free_bytes / (1024 ** 3)`.
     - Update `system_state.disk_state` according to the combined hysteresis state machine:
       - **Hard Stop Trigger**: If `min_e_free_pct < config.DISK_HARD_STOP_PCT` (`15.0%`, `< 139.73 GiB` on `E:`) **OR** `sys_free_gib < config.SYS_DRIVE_HARD_STOP_GIB` (`< 10.0 GiB` free on `C:`, reason `DISK_LOW_SYSTEM_DRIVE`): set `disk_state = 'HARD_STOP'`. Skip claiming jobs (and API rejects new submissions with `507 Insufficient Storage` using `DISK_LOW_SYSTEM_DRIVE` or `DISK_WATERMARK_HARD_STOP`).
       - **Hysteresis Hold**: Else if current `disk_state == 'HARD_STOP'` and (`min_e_free_pct < config.DISK_RESUME_PCT` [`16.0%`, `< 149.04 GiB` on `E:`] **OR** `sys_free_gib < config.SYS_DRIVE_RESUME_GIB` [`< 11.0 GiB` free on `C:`]): remain in `'HARD_STOP'` and skip claiming.
       - **Soft Warning**: Else if `min_e_free_pct < config.DISK_SOFT_WARN_PCT` (`20.0%`, `< 186.30 GiB` on `E:`) **OR** `sys_free_gib < config.SYS_DRIVE_SOFT_WARN_GIB` (`< 20.0 GiB` free on `C:`): set `disk_state = 'SOFT_WARN'` (continue running jobs; UI displays low-disk banner; trigger immediate retention reaper tick).
       - **Normal**: Else set `disk_state = 'NORMAL'`.
   - **Gate D — Peek Candidate Model & Multi-Artifact SHA-256 Verification (`model_artifacts` under `MODELS_DIR`)**:
     - Peek oldest FIFO `QUEUED` job (`ORDER BY queued_at ASC, created_at ASC LIMIT 1`) and join `models`.
     - If `model.enabled == 0`: fail job (`MODEL_DISABLED`) and continue.
     - If `config.INFERENCE_BACKEND == "comfyui"` and `model.backend == "comfyui"`:
       - Verify ComfyUI loopback health (`GET http://127.0.0.1:8188/system_stats`, timeout `3.0s`). If unreachable, auto-pause queue with `pause_reason = 'COMFYUI_UNREACHABLE'` (never drop or lose queued jobs!).
       - Fetch all `model_artifacts` rows for `model.id` (seeded from `E:\Local-AI\workflows\models_manifest.json`). A `comfyui` model MUST have `>= 1` artifact row; **every** row (`checkpoint`, `vae`, `lora`, `unet`, `clip`, `vae_encoder`) is verified:
         1. Reject any `relpath` containing `..` or leading `/`/`\`; resolve `artifact_path = (config.MODELS_DIR / row.relpath).resolve()` and assert `artifact_path.is_relative_to(config.MODELS_DIR.resolve())` (`E:\Local-AI\models`).
         2. Verify `artifact_path.is_file()` and compare `(st_size, st_mtime_ns)` against `(row.verified_file_size, row.verified_mtime_ns)`. If unverified or changed on disk, stream SHA-256 in `1 MiB` chunks and compare against `row.expected_sha256`, updating `verified_file_size`, `verified_mtime_ns`, and `last_verified_at`.
         3. If all artifacts pass, ensure `models.sha256_verified = 1`. On any missing file or SHA-256 mismatch, set `models.enabled = 0, sha256_verified = 0`, write critical `audit_events` (`MODEL_CHECKSUM_FAILED`), and fail the candidate job with `MODEL_CHECKSUM_MISMATCH`.
   - **Gate E — NVML Effective Free VRAM Guard & Transient `vram_deferred` Auto-Resume (`comfyui` backend)**:
     - Query GPU metrics via `nvidia-ml-py` (`pynvml`), falling back to `nvidia-smi --query-gpu=name,memory.total,memory.used,memory.free,temperature.gpu,utilization.gpu --format=csv,noheader,nounits` executed with `creationflags=subprocess.CREATE_NO_WINDOW` on Windows.
     - Compute `effective_free_vram_mib = vram_free_mib + comfyui_own_process_vram_mib` (via `nvmlDeviceGetComputeRunningProcesses`, accounting for ComfyUI's warm-cached weights so back-to-back Studio jobs do not false-trigger, while external 1440p games consuming VRAM reduce `effective_free_vram_mib`).
     - If `effective_free_vram_mib < model.min_free_vram_mib` (while `gaming_mode_enabled == 0` and `queue_paused == 0`):
       - Do **NOT** set manual `queue_paused = 1`.
       - Instead set transient **`system_state.vram_deferred = 1, vram_deferred_reason = 'GPU_BUSY_EXTERNAL_APP'`**, emit an `audit_events` record (`QUEUE_VRAM_DEFERRED` on `0 -> 1` transition), leave all `QUEUED` jobs waiting safely, and back off VRAM re-checks to every **`30s`** (while continuing `3s` lease heartbeats and `shutdown_requested` checks).
       - Once the external app frees VRAM and `effective_free_vram_mib >= model.min_free_vram_mib`, **automatically clear `system_state.vram_deferred = 0, vram_deferred_reason = NULL`** and immediately proceed to claim the job!
3. **Atomic Single-Job Claim (`BEGIN IMMEDIATE`)**:
   - Inside `BEGIN IMMEDIATE`:
     - Verify `SELECT COUNT(*) FROM jobs WHERE status IN ('RUNNING', 'CANCELLING')` is `0`.
     - Verify `SELECT COUNT(*) FROM jobs WHERE session_id = :sid AND status IN ('RUNNING', 'CANCELLING')` `< PER_SESSION_ACTIVE_JOBS`.
     - Execute `UPDATE jobs SET status = 'RUNNING', started_at = :now, worker_id = :wid, progress_pct = 1, is_mock = :is_mock WHERE id = :jid AND status = 'QUEUED'`.

### 8.1b `models_manifest.json` Schema & Seed Mapping (authoritative: this spec)

`E:\Local-AI\workflows\models_manifest.json` (reference example in `comfyui_and_lan_runbook.md` §6.2) is seeded into SQLite at startup. Mapping:

| Manifest key | DB target | Rule |
|---|---|---|
| `model_id` | `models.id` | |
| `workflow_path` | `models.workflow_file` | basename only: `Path(workflow_path).name`, resolved under `WORKFLOWS_DIR` |
| `allowed_resolutions` (`"WxH"` strings) | `models.allowed_resolutions` JSON `[{width,height,label}]` | parse `WxH`; label = the string |
| `license.weights_spdx_or_name` / `license.use_restrictions_url` | `license_spdx` / `license_url` | other license text → `license_notes` |
| `artifacts[].role` | `model_artifacts.artifact_role` | |
| `artifacts[].relpath`, `expected_sha256` | `model_artifacts.relpath`, `expected_sha256` | relpath under `MODELS_DIR` |
| `artifacts[].size_bytes` | compared to `verified_file_size` | mismatch → re-hash |
| `backend` | `models.backend` | default `comfyui` |
| `min_cfg` / `max_cfg` / `default_cfg` | same columns | default `1.0` / `15.0` / `7.0` |
| `task_type` | `models.task_type` | `txt2img` \| `img2img` \| `video` |

A `mock-sdxl-v1` model with `backend: "mock"` and no artifacts is always seeded. Unknown keys are ignored; missing required keys fail closed (model stays disabled).

Also: leaf cert `key_encipherment=False` (ECDSA); the Studio venv may fall back to a `uv`-managed Python 3.12 if any cp315 wheel is unavailable (same as runbook §5.1); backup filename is `studio_backup_<UTC_YYYYMMDD_HHMMSS>.sqlite3`; for `LAN_HTTPS` direct-TLS bind `0.0.0.0:8443` with the scoped Private-profile firewall rule (so loopback owner access works), or use Caddy.

### 8.2 Pluggable `InferenceBackend` Protocol & `MockInferenceBackend` (`Finding #11`)

Defined in `app/worker/backends/base.py`:

```python
class InferenceBackend(Protocol):
    backend_name: Literal["comfyui", "mock"]

    async def check_health(self) -> BackendHealth: ...
    async def execute_job(
        self,
        job: JobRecord,
        model: ModelRecord,
        on_progress: Callable[[int], Awaitable[None]],
        should_cancel: Callable[[], Awaitable[bool]],
        persist_prompt_id: Callable[[str], Awaitable[None]],
    ) -> GeneratedOutputFile: ...
```

- **`MockInferenceBackend` (`INFERENCE_BACKEND="mock"`)**:
  - Designed for deterministic CI, automated `pytest` verification, and UI/queue smoke testing before multi-GB checkpoints are downloaded.
  - Simulates `8` deterministic progress steps (`10% -> 95%`, total `~0.8s` in dev or `0.05s` in tests), checking `should_cancel()` at every step so mid-run `RUNNING -> CANCELLING -> CANCELLED` is deterministically testable without a GPU!
  - Synthesizes a clean deterministic PNG (`job.width x job.height`, seeded by `job.seed`) using Pillow `ImageDraw` with an explicit diagonal visual banner: **`[MOCK MODE] SYNTHETIC TEST OUTPUT • SEED <seed>`**.
  - Sets `jobs.is_mock = 1`, and `/api/health` + `/api/queue/status` expose `"inference_backend": "mock"` and `"mock_mode": true` so the UI displays an unmistakable amber **`[MOCK MODE]`** badge in the top header and gallery cards.

### 8.3 Fixed Workflow JSON & Typed Dict Patching (`app/worker/workflow_patcher.py`, `Finding #2`)

User requests NEVER supply ComfyUI node graphs, node IDs, custom nodes, or file paths. Approved models and their multi-artifact SHA-256 entries are cataloged in `E:\Local-AI\workflows\models_manifest.json`, and each approved workflow consists of two read-only files in `E:\Local-AI\workflows\`:
1. `<workflow_id>.json`: Exact ComfyUI API-format prompt dictionary (`dict[str, dict]`).
2. `<workflow_id>.spec.json`: Typed mapping schema:

```json
{
  "workflow_id": "sdxl_txt2img_base",
  "task_type": "txt2img",
  "workflow_sha256": "<64-char-hex-of-json-file>",
  "bindings": {
    "checkpoint_name": { "node_id": "4", "class_type": "CheckpointLoaderSimple", "input_key": "ckpt_name" },
    "positive_prompt": { "node_id": "6", "class_type": "CLIPTextEncode", "input_key": "text" },
    "negative_prompt": { "node_id": "7", "class_type": "CLIPTextEncode", "input_key": "text" },
    "width":           { "node_id": "5", "class_type": "EmptyLatentImage", "input_key": "width" },
    "height":          { "node_id": "5", "class_type": "EmptyLatentImage", "input_key": "height" },
    "seed":            { "node_id": "3", "class_type": "KSampler", "input_key": "seed" },
    "steps":           { "node_id": "3", "class_type": "KSampler", "input_key": "steps" },
    "cfg":             { "node_id": "3", "class_type": "KSampler", "input_key": "cfg" },
    "filename_prefix": { "node_id": "9", "class_type": "SaveImage", "input_key": "filename_prefix" }
  }
}
```

**Patching Rules**:
1. Verify SHA-256 of `<workflow_id>.json` matches `workflow_sha256` in `<workflow_id>.spec.json`.
2. `graph = copy.deepcopy(parsed_workflow_dict)` — **ZERO raw string `.replace()`, ZERO regex, ZERO `format()`/Jinja templating on JSON text** (eliminating JSON-injection attacks via quotes/backslashes in user prompts).
3. For every binding in `bindings`, assert `node_id in graph`, `graph[node_id]["class_type"] == expected_class_type`, and `"inputs" in graph[node_id]`.
4. Assign typed Python primitives directly:
   - `positive_prompt`: `str(job.prompt)`
   - `negative_prompt`: `str(job.negative_prompt or "")`
   - `width`: `int(job.width)`, `height`: `int(job.height)` (validated against `model.allowed_resolutions_json`)
   - `steps`: `int(job.steps)` (`<= model.max_steps`), `cfg`: `float(job.cfg)`
   - `seed`: `int(job.seed)` (`0 <= seed <= 9_007_199_254_740_991`, IEEE-754 JS safe integer)
   - `filename_prefix`: **`f"studio_job_{job.id}"`** (strictly flat prefix — zero `/` or `\` subfolder separators!)
   - *(Phase 2 `img2img` only)*: Stage sanitized `data/inputs/<uuid>.png` to `COMFYUI_DIR/input/studio_in_<job.id>.png` and bind `LoadImage.inputs.image = f"studio_in_{job.id}.png"`.

### 8.4 Immediate `comfy_prompt_id` Persistence & WS -> HTTP Fallback (`Findings #10, #11`)

1. Worker submits `POST http://127.0.0.1:8188/prompt` with `{"prompt": graph, "client_id": worker_client_id}`.
2. **Immediate SQLite Commit**: Before waiting for execution, worker immediately executes `BEGIN IMMEDIATE; UPDATE jobs SET comfy_prompt_id = :pid WHERE id = :jid; COMMIT;` (`persist_prompt_id(comfy_prompt_id)`). If the worker crashes 1 millisecond later, startup reconciliation knows the exact `comfy_prompt_id`.
3. **Dual-Channel Progress Tracking**:
   - Primary: Connect to `ws://127.0.0.1:8188/ws?clientId=<worker_client_id>`, parsing `progress` messages (`value / max -> progress_pct`) and `executing` (`node is None and prompt_id == comfy_prompt_id` -> execution finished) or `execution_error`.
   - Automatic Fallback: Every `1.5s` (and immediately if the WebSocket disconnects or errors), poll `GET http://127.0.0.1:8188/history/{comfy_prompt_id}` and `GET http://127.0.0.1:8188/queue` via `httpx.AsyncClient` so a dropped WebSocket frame never hangs a job.

### 8.5 Output Ingestion & Mandatory ComfyUI Storage/History Scrub (`Finding #2`)

1. **Strict Output Extraction**:
   - Inspect `/history/{comfy_prompt_id}` outputs for the bound `SaveImage` `node_id`.
   - Validate output image metadata:
     - `subfolder` MUST be `""` (empty string; reject any path traversal).
     - `type` MUST be `"output"`.
     - `filename` MUST match `^studio_job_<job_id>_[0-9]+_\.png$` (no `/`, `\`, or `..`).
   - Fetch image bytes either directly from `(config.COMFYUI_DIR / "output" / filename).resolve()` (verifying `.is_relative_to((config.COMFYUI_DIR / "output").resolve())`) or via `GET http://127.0.0.1:8188/view?filename=<filename>&subfolder=&type=output`.
2. **Verification & Private Storage Commit**:
   - Verify output with Pillow (`Image.open`, `load()`, dimensions match expected bounds), re-save clean pixel buffer without ComfyUI `prompt`/`workflow` PNG `tEXt` metadata chunks (!) into `E:\Local-AI\data\outputs\<output_uuid>.png`, and generate `E:\Local-AI\data\thumbs\<output_uuid>.webp`.
   - *Important Privacy Detail*: ComfyUI's `SaveImage` embeds the full raw prompt and workflow JSON inside PNG `tEXt` metadata chunks by default! Stripping `tEXt` chunks during ingestion ensures exported images do not leak internal server node graphs or unintended metadata.
3. **Mandatory `finally:` Cleanup in ComfyUI (`SUCCEEDED`, `FAILED`, and `CANCELLED`)**:
   - Always execute in `finally:`:
     1. Unlink any file matching `studio_job_<job.id>*` inside `COMFYUI_DIR/output/` (if present on local filesystem).
     2. Unlink any staged `studio_in_<job.id>*` inside `COMFYUI_DIR/input/`.
     3. Send `POST http://127.0.0.1:8188/history` with JSON body `{"delete": [comfy_prompt_id]}` so ComfyUI's in-memory `/history` never retains user prompts or output references.

### 8.6 Race-Free Cancellation Protocol (`Finding #9`)

1. **API Boundary Rule**: `POST /api/jobs/{job_id}/cancel` **NEVER** makes network calls to ComfyUI.
   - If `job.status == 'QUEUED'`: atomically updates `status = 'CANCELLED', cancel_requested_at = now, finished_at = now, expires_at = COALESCE(expires_at, now + INPUT_RETENTION_HOURS)`.
   - If `job.status == 'RUNNING'`: atomically updates `status = 'CANCELLING', cancel_requested_at = now` and returns `202 Accepted` with the `CANCELLING` job state.
   - If `job.status == 'CANCELLING'`: idempotent `202 Accepted`.
2. **Worker Cancellation Execution**:
   - Every `0.5s` during `execute_job`, worker polls `should_cancel()` (checking `SELECT status FROM jobs WHERE id = ?` == `'CANCELLING'` or `system_state.shutdown_requested == 1`) and checks `elapsed > config.JOB_TIMEOUT_SECONDS` (`300s`).
   - When cancellation or timeout triggers on `ComfyUIBackend`:
     1. Query `GET http://127.0.0.1:8188/queue`.
     2. Check `queue_pending` (entries `[idx, prompt_id, ...]`): if `comfy_prompt_id` is in `queue_pending`, call `POST /queue` with `{"delete": [comfy_prompt_id]}`.
     3. Re-query `GET /queue` (closing the pending-to-running promotion window).
     4. Check `queue_running`: **ONLY IF** `comfy_prompt_id` is currently in `queue_running`, call `POST /interrupt` with `{"prompt_id": comfy_prompt_id}`.
     5. Poll `GET /queue` every `0.5s` for up to a bounded **`15.0s` cooldown** until `comfy_prompt_id` is no longer present in `queue_running`.
     6. Run the mandatory `finally:` ComfyUI file + `/history` cleanup (§8.5.3).
     7. Transition SQLite job state `CANCELLING -> CANCELLED` (`finished_at = now`, `expires_at = COALESCE(expires_at, now + INPUT_RETENTION_HOURS)`) — or `RUNNING -> FAILED` with `error_code = 'JOB_TIMEOUT'` (`expires_at = now + INPUT_RETENTION_HOURS`) on timeout — before claiming the next job!

### 8.7 Deterministic Startup Reconciliation (`Finding #10`)

Before entering the main claim loop on startup, `app.worker` inspects every job in SQLite where `status IN ('SUBMITTED', 'VALIDATING', 'RUNNING', 'CANCELLING')`. **The worker MUST NEVER automatically re-submit a prompt to ComfyUI on restart** (guaranteeing zero duplicate GPU inference):

| DB State at Worker Startup | `comfy_prompt_id` | ComfyUI Reachable & State (`/queue` + `/history/{id}`) | Deterministic Reconciliation Action |
| :--- | :---: | :--- | :--- |
| `SUBMITTED` or `VALIDATING` | `NULL` | *(any; `created_at <= now - 120s`)* | API crashed mid-validation. Unlink any staged upload and mark `FAILED_VALIDATION` (`error_code = 'VALIDATION_TIMEOUT_OR_CRASH'`, `finished_at = now`, `expires_at = now + INPUT_RETENTION_HOURS`). |
| `RUNNING` | `NULL` | *(any)* | Worker died before `POST /prompt` returned. Mark `FAILED` (`error_code = 'WORKER_RESTART_BEFORE_SUBMIT'`, `finished_at = now`, `expires_at = now + INPUT_RETENTION_HOURS`). |
| `CANCELLING` | `NULL` | *(any)* | Cancel requested before ComfyUI submission completed. Mark `CANCELLED` (`finished_at = now`, `expires_at = COALESCE(expires_at, now + INPUT_RETENTION_HOURS)`). |
| `RUNNING` or `CANCELLING` | Present | `MockInferenceBackend` active, OR ComfyUI unreachable | Cannot verify or re-attach to dead mock/unreachable engine. Clean any local temp files; mark `FAILED` (`ORPHANED_AFTER_RESTART`) if `RUNNING`, or `CANCELLED` if `CANCELLING` (setting `expires_at = COALESCE(expires_at, now + INPUT_RETENTION_HOURS)`). |
| `RUNNING` | Present | Found in `/history/{id}` with valid outputs | Job finished in ComfyUI while worker was restarting! Ingest output + thumbnail (§8.5), scrub ComfyUI files + `/history`, mark `SUCCEEDED` (`expires_at = now + OUTPUT_RETENTION_HOURS`). |
| `RUNNING` | Present | Present in `/queue` (`queue_running` or `queue_pending`) | Re-attach live monitoring loop (`wait_for_existing_prompt(comfy_prompt_id)`) without re-submitting! |
| `CANCELLING` | Present | Present in `/queue` or `/history/{id}` | Execute §8.6 queue-delete / verified `/interrupt` + §8.5.3 ComfyUI file & `/history` scrub, then mark `CANCELLED` (`expires_at = COALESCE(expires_at, now + INPUT_RETENTION_HOURS)`). |
| `RUNNING` | Present | Absent from both `/queue` and `/history/{id}` | ComfyUI also restarted or lost the job. Clean any partial `studio_job_<id>*` files and mark `FAILED` (`ORPHANED_AFTER_RESTART`, `expires_at = now + INPUT_RETENTION_HOURS`). |

### 8.8 Windows Sleep Inhibition Thread (`app/worker/power.py`, `Finding #12`)

Although host AC Sleep (`STANDBYIDLE`) is now verified `0x00000000` (`Disabled / Never`) via `powercfg` on `BERA`, `app/worker/power.py` retains programmatic sleep inhibition as **defense-in-depth** in case a future Windows 11 Pro feature update or power-plan switch resets the standby timeout. Because Windows `SetThreadExecutionState` flags are **per-OS-thread** (calling it from random `asyncio` threadpool workers fails to clear or hold the state reliably), `app/worker/power.py` spawns **one dedicated persistent `threading.Thread(name="win32-power-guard", daemon=True)`** communicating via a thread-safe `threading.Event` / command queue:
- Calls `ctypes.windll.kernel32.SetThreadExecutionState`:
  - `ES_CONTINUOUS = 0x80000000`
  - `ES_SYSTEM_REQUIRED = 0x00000001`
  - (Notably omits `ES_DISPLAY_REQUIRED` so the owner's 1440p monitor can still turn off normally to save power!)
- Whenever `(SELECT COUNT(*) FROM jobs WHERE status IN ('SUBMITTED', 'VALIDATING', 'QUEUED', 'RUNNING', 'CANCELLING')) > 0`, the power thread asserts `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` (refreshing every `30s`) and sets `worker_heartbeats.sleep_inhibited = 1`.
- Once active + queued jobs return to `0` (and unconditionally in `atexit` / `SIGINT` / `SIGTERM` shutdown), the exact same OS thread calls `SetThreadExecutionState(ES_CONTINUOUS)` and sets `sleep_inhibited = 0`, releasing the execution-state lock cleanly.

### 8.9 Retention Reaper & Redacted Rotating Logs (`Finding #14`)

1. **Retention & Lock-Retry Reaper** (runs every `REAPER_INTERVAL_SEC = 30s` inside worker):
   - **Stale Validation Sweep**: Finds any jobs stuck in `status IN ('SUBMITTED', 'VALIDATING') AND created_at <= :now_minus_120s` -> unlinks any staged input file and transitions to `FAILED_VALIDATION` (`error_code = 'VALIDATION_TIMEOUT_OR_CRASH'`, `finished_at = now`, `expires_at = now + INPUT_RETENTION_HOURS`) so crashed requests never leak per-session quota or pin `win32-power-guard`.
   - **TTL Expiration & Prompt Scrub**: Finds jobs where `status IN ('SUCCEEDED', 'FAILED', 'FAILED_VALIDATION', 'CANCELLED', 'QUARANTINED') AND expires_at IS NOT NULL AND expires_at <= now` -> transitions `status = 'EXPIRED'` and scrubs **`prompt = '[EXPIRED]'`** and **`negative_prompt = NULL`**.
   - **Lock-Tolerant Artifact File Purge**: Finds any jobs where `files_purged == 0` AND (`status IN ('EXPIRED', 'DELETED', 'CANCELLED', 'FAILED_VALIDATION')` OR (`status == 'FAILED'` AND `expires_at <= now`)) AND (`next_purge_retry_at IS NULL OR next_purge_retry_at <= now`):
     - Attempts `Path.unlink(missing_ok=True)` on each unpurged `job_artifacts` file.
     - On `PermissionError` / `OSError` (Windows file lock during active download): increments `purge_retry_count`, records `last_purge_error = type(exc).__name__`, schedules exponential retry (`next_purge_retry_at`), and continues cleanly.
     - Once all artifacts for the job are unlinked (`purged_at = now`), sets `jobs.files_purged = 1`.
   - Also cleans expired `invite_codes`, stale `login_rate_limits` (`last_failure_at < now - 24h`), and temp `.tmp` files in `data/inputs`, `data/outputs`, `data/thumbs` older than `1 hour`.
2. **Redacted Rotating Logs (`app/logging_utils.py`)**:
   - Uses `logging.handlers.RotatingFileHandler` (`maxBytes=10_485_760`, `backupCount=5`, `encoding="utf-8"`) writing to `E:\Local-AI\data\logs\api.log` and `worker.log`.
   - Attaches `SensitiveDataRedactionFilter` scrubbing any dict keys or regex patterns matching `prompt`, `negative_prompt`, `password`, `passcode`, `invite_code`, `csrf_token`, `studio_session`, `Authorization`, or `Cookie` before formatting log lines.

---

## 9. Full REST API Specification & Frontend UX Specification

### 9.1 Standard JSON Error Envelope

Every non-2xx API response returns JSON with `Content-Type: application/json`:

```json
{
  "error": {
    "code": "QUEUE_FULL",
    "message": "Your session queue limit (3 waiting jobs) has been reached.",
    "details": {}
  }
}
```

Standard `error.code` values:
`INVALID_HOST_HEADER` (`400`), `INVALID_FORWARDED_HEADERS` (`400`), `ORIGIN_VALIDATION_FAILED` (`403`), `CSRF_VALIDATION_FAILED` (`403`), `AUTH_NOT_CONFIGURED` (`503`), `AUTH_REQUIRED` (`401`), `INVALID_CREDENTIALS` (`401`), `RATE_LIMITED` (`429`), `ADMIN_REQUIRED` (`403`), `ADMIN_STEPUP_REQUIRED` (`403`), `FEATURE_DISABLED` (`403`), `JOB_NOT_FOUND` (`404`), `UPLOAD_TOO_LARGE` (`413`), `UNSUPPORTED_MEDIA_TYPE` (`415`), `ANIMATED_IMAGE_NOT_ALLOWED` (`422`), `IMAGE_DIMENSIONS_OUT_OF_RANGE` (`422`), `CORRUPT_OR_UNSAFE_IMAGE` (`422`), `SAFETY_POLICY_VIOLATION` (`422`), `VALIDATION_ERROR` (`422`), `QUEUE_PAUSED` (`409`), `JOB_NOT_CANCELLABLE` (`409`), `QUEUE_FULL` (`429`), `DAILY_QUOTA_EXCEEDED` (`429`), `DISK_WATERMARK_HARD_STOP` (`507`), `DISK_LOW_SYSTEM_DRIVE` (`507`).

### 9.2 Complete REST Endpoint Catalog

All mutating endpoints (`POST`, `PATCH`, `DELETE`) enforce `Host` + `Origin`/`Referer` + `X-CSRF-Token` (§6.2–§6.4).

| Method & Path | Auth Level | CSRF | Success Code | Purpose |
| :--- | :---: | :---: | :---: | :--- |
| `GET /api/health` | Public | No | `200` | Liveness, `runtime_mode`, `inference_backend`, `mock_mode`, `auth_configured`, `vram_deferred`, `lan_notice`, phase flags. |
| `GET /api/auth/csrf` | Public / Session | No | `200` | Clears stale cookie if invalid/expired; bootstraps pre-auth CSRF cookie/token OR returns current session state + post-auth `csrf_token`. |
| `POST /api/auth/login` | Public / Session | **Yes** | `200` | Authenticates via User Passcode or Invite Code; **rotates session cookie & `csrf_token`**. |
| `POST /api/auth/admin/login` | Public / Session | **Yes** | `200` | Authenticates via Admin Password; **rotates session cookie & `csrf_token`**. |
| `POST /api/auth/logout` | User / Admin | **Yes** | `200` | Revokes active session in DB, clears session cookie, issues fresh pre-auth CSRF token. |
| `GET /api/models` | User / Admin | No | `200` | Lists models visible to users (enabled Phase 1 models + Phase 2/3 capability metadata). |
| `GET /api/queue/status` | User / Admin | No | `200` | Global queue depth, pause/gaming/disk state, worker online flag, and caller's quota counters. |
| `POST /api/jobs` | User / Admin | **Yes** | `201` | Submits a Phase 1 `txt2img` generation job (`SUBMITTED -> VALIDATING -> QUEUED`). |
| `POST /api/jobs/validate-upload` | User / Admin | **Yes** | `200` | `multipart/form-data` (`file`) upload validator/sanitizer test bench (validates & discards temp file or stages preview diagnostics). |
| `POST /api/jobs/edit` | User / Admin | **Yes** | `201` / `403` | `multipart/form-data` Phase 2 `img2img` job; returns `403 FEATURE_DISABLED` while `ENABLE_PHASE2_EDIT=False`. |
| `GET /api/jobs` | User / Admin | No | `200` | Lists caller's own non-deleted/non-expired/non-quarantined jobs (`?limit=30&cursor=...`). |
| `GET /api/jobs/{job_id}` | Owner / Admin | No | `200` / `404` | Returns single job status, `progress_pct`, `queue_position`, artifact URLs (`404` if not owner). |
| `POST /api/jobs/{job_id}/cancel` | Owner / Admin | **Yes** | `200` / `202` | `QUEUED -> CANCELLED` (`200`) or `RUNNING -> CANCELLING` (`202`); `404` if not owner. |
| `DELETE /api/jobs/{job_id}` | Owner / Admin | **Yes** | `200` | Transitions job to `DELETED`, scrubs prompts, and unlinks input/output/thumb files (`404` if not owner). |
| `POST /api/jobs/{job_id}/report` | Owner / Admin | **Yes** | `200` | Quarantines `SUCCEEDED` job (`QUARANTINED`) and opens an Admin `content_reports` ticket. |
| `GET /api/jobs/{job_id}/output` | Owner / Admin | No | `200` | Streams primary PNG with hardened `nosniff`/`no-store`/sandbox CSP headers (`?download=1` for attachment). |
| `GET /api/jobs/{job_id}/thumb` | Owner / Admin | No | `200` | Streams 384px WebP thumbnail with hardened headers. |
| `GET /api/jobs/{job_id}/input` | Owner / Admin | No | `200` | Streams sanitized PNG input (when `kind='input'` exists). |
| `POST /api/admin/step-up` | Admin | **Yes** | `200` | Verifies Admin password; activates 5-minute destructive step-up window (`admin_stepup_until`). |
| `GET /api/admin/overview` | Admin | No | `200` | Full GPU/VRAM/Temp, RAM, Multi-Volume Disk, Worker Heartbeat, Queue, Per-Model metrics, Audit events. |
| `POST /api/admin/queue/pause` | Admin | **Yes** | `200` | Sets `queue_paused = 1`, `pause_reason = "ADMIN_PAUSED"`. |
| `POST /api/admin/queue/resume` | Admin | **Yes** | `200` | Clears `queue_paused = 0`, `pause_reason = NULL` (refuses with `507` if `disk_state == 'HARD_STOP'`). |
| `POST /api/admin/gaming-mode` | Admin | **Yes** | `200` | Toggles `gaming_mode_enabled` (`{"enabled": true \| false}`) and resets `gaming_vram_freed = 0` so worker triggers ComfyUI `/free` on enable. |
| `PATCH /api/admin/models/{model_id}` | Admin | **Yes** | `200` | Enables/disables model (`{"enabled": true \| false}`), verifying **all** `model_artifacts` SHA-256 rows under `MODELS_DIR` before enabling `comfyui` models. |
| `GET /api/admin/invites` | Admin | No | `200` | Lists invite codes (prefix, label, uses, expiry, revoked). |
| `POST /api/admin/invites` | Admin + **Step-Up** | **Yes** | `201` | Generates new CSPRNG invite code (raw code returned **once** at creation). |
| `DELETE /api/admin/invites/{invite_id}` | Admin + **Step-Up** | **Yes** | `200` | Marks invite code `revoked = 1`. |
| `POST /api/admin/sessions/revoke` | Admin + **Step-Up** | **Yes** | `200` | Revokes all active user sessions (preserving caller's own admin session unless `include_self=true`). |
| `POST /api/admin/storage/purge-expired` | Admin + **Step-Up** | **Yes** | `200` | Immediately runs retention expiration & file-unlink purge pass; returns counts freed. |
| `POST /api/admin/db/backup` | Admin + **Step-Up** | **Yes** | `201` | Runs online SQLite `.backup()` + `PRAGMA integrity_check`; returns backup filename & byte size. |
| `GET /api/admin/reports` | Admin | No | `200` | Lists `content_reports` (`?resolution=OPEN`) with job metadata (no raw prompt unless revealed). |
| `POST /api/admin/reports/{report_id}/resolve` | Admin + **Step-Up** | **Yes** | `200` | `{"action": "PURGE" \| "DISMISS"}` on quarantined job report. |
| `DELETE /api/admin/jobs/{job_id}` | Admin + **Step-Up** | **Yes** | `200` | Force-cancels or force-deletes/purges any job across all sessions. |
| `POST /api/admin/system/emergency-shutdown` | Admin + **Step-Up** | **Yes** | `202` | Sets `queue_paused = 1, shutdown_requested = 1`, marks active job `CANCELLING` so worker interrupts/frees ComfyUI & exits, then stops Uvicorn. |

### 9.3 Canonical Request & Response JSON Contracts

 Backend Pydantic schemas (`backend/app/schemas/*.py`) and Frontend TypeScript interfaces (`frontend/src/types/api.ts`) MUST use these **exact field names**:

1. **`GET /api/health` (`200 OK`)**:
```json
{
  "status": "ok",
  "app_name": "Free AI Studio",
  "version": "1.0.0",
  "runtime_mode": "DEV_LOOPBACK_HTTP",
  "inference_backend": "mock",
  "mock_mode": true,
  "auth_configured": true,
  "vram_deferred": false,
  "vram_deferred_reason": null,
  "lan_notice": "Local Home Wi-Fi / LAN Only — Zero External Cloud Calls",
  "features": {
    "phase1_txt2img": true,
    "phase2_img2img": false,
    "phase3_video": false
  }
}
```

2. **`GET /api/auth/csrf` (`200 OK`)** *(also returned by `POST /api/auth/login` and `POST /api/auth/admin/login`)*:
```json
{
  "authenticated": true,
  "role": "user",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "csrf_token": "8f4e2b...",
  "idle_expires_at": "2026-12-25T03:00:00.000Z",
  "absolute_expires_at": "2026-12-31T15:00:00.000Z",
  "admin_stepup_until": null,
  "allow_shared_user_passcode": true
}
```
- **`POST /api/auth/login` Request**:
  `{ "auth_type": "passcode" | "invite_code", "credential": "string" }`
- **`POST /api/auth/admin/login` Request**:
  `{ "password": "string" }`

3. **`GET /api/models` (`200 OK`)**:
```json
{
  "models": [
    {
      "id": "mock-sdxl-v1",
      "display_name": "SDXL Studio Preview (Mock)",
      "phase": 1,
      "task_type": "txt2img",
      "backend": "mock",
      "enabled": true,
      "sha256_verified": true,
      "min_free_vram_mib": 0,
      "allowed_resolutions": [
        { "width": 1024, "height": 1024, "label": "1:1 Square (1024×1024)" },
        { "width": 832, "height": 1216, "label": "2:3 Portrait (832×1216)" },
        { "width": 1216, "height": 832, "label": "3:2 Landscape (1216×832)" }
      ],
      "default_steps": 20,
      "max_steps": 40,
      "min_cfg": 1.0,
      "max_cfg": 12.0,
      "default_cfg": 7.0,
      "license_spdx": "Apache-2.0",
      "license_url": "https://www.apache.org/licenses/LICENSE-2.0"
    }
  ]
}
```

4. **`GET /api/queue/status` (`200 OK`)**:
```json
{
  "queue_paused": false,
  "pause_reason": null,
  "gaming_mode_enabled": false,
  "vram_deferred": false,
  "vram_deferred_reason": null,
  "disk_state": "NORMAL",
  "worker_online": true,
  "inference_backend": "mock",
  "mock_mode": true,
  "global_queued_count": 1,
  "global_running_count": 1,
  "global_max_queued": 20,
  "my_active_count": 0,
  "my_queued_count": 1,
  "my_daily_used": 4,
  "quotas": {
    "per_session_active_jobs": 1,
    "per_session_queued_jobs": 3,
    "per_session_daily_jobs": 50,
    "job_timeout_seconds": 300,
    "output_retention_hours": 48
  }
}
```

5. **`POST /api/jobs` Request & `JobDetail` Response (`201 Created` / `200 OK`)**:
- **Request**:
```json
{
  "model_id": "mock-sdxl-v1",
  "prompt": "A cozy wooden cabin by a misty mountain lake at sunrise, warm lantern light",
  "negative_prompt": "blurry, watermark, distorted",
  "width": 1024,
  "height": 1024,
  "steps": 20,
  "cfg": 7.0,
  "seed": 424242
}
```
*(If `"seed": null` is omitted/null, server generates `secrets.randbelow(2**53 - 1)` so user always gets a reproducible recorded seed.)*
- **Response (`JobDetail`)**:
```json
{
  "id": "b6d9f1a4-731e-4b0a-92e8-2190c6f3d111",
  "task_type": "txt2img",
  "model_id": "mock-sdxl-v1",
  "status": "QUEUED",
  "is_mock": true,
  "prompt": "A cozy wooden cabin by a misty mountain lake at sunrise, warm lantern light",
  "negative_prompt": "blurry, watermark, distorted",
  "width": 1024,
  "height": 1024,
  "steps": 20,
  "cfg": 7.0,
  "seed": 424242,
  "progress_pct": 0,
  "queue_position": 1,
  "error_code": null,
  "error_message": null,
  "created_at": "2026-12-24T15:10:00.120Z",
  "queued_at": "2026-12-24T15:10:00.125Z",
  "started_at": null,
  "finished_at": null,
  "expires_at": null,
  "duration_ms": null,
  "output_url": null,
  "download_url": null,
  "thumb_url": null
}
```
*(When `status == "SUCCEEDED"`, `output_url = "/api/jobs/<id>/output"`, `download_url = "/api/jobs/<id>/output?download=1"`, and `thumb_url = "/api/jobs/<id>/thumb"`.)*
- **`GET /api/jobs` Response**: `{ "jobs": [ /* array of JobDetail */ ], "next_cursor": null }`
- **`POST /api/jobs/validate-upload` Response (`200 OK`)**:
  `{ "valid": true, "detected_format": "JPEG", "sanitized_mime": "image/png", "width": 1536, "height": 2048, "original_bytes": 1843200, "sanitized_bytes": 2410992, "metadata_stripped": true }`

6. **`GET /api/admin/overview` (`200 OK`)**:
```json
{
  "system_state": {
    "queue_paused": false,
    "pause_reason": null,
    "gaming_mode_enabled": false,
    "gaming_vram_freed": false,
    "vram_deferred": false,
    "vram_deferred_reason": null,
    "allow_shared_user_passcode": true,
    "disk_state": "NORMAL",
    "shutdown_requested": false,
    "runtime_mode": "DEV_LOOPBACK_HTTP",
    "inference_backend": "mock",
    "mock_mode": true
  },
  "worker": {
    "online": true,
    "worker_id": "worker-bera-14200",
    "status": "IDLE",
    "active_job_id": null,
    "comfyui_reachable": false,
    "sleep_inhibited": false,
    "last_heartbeat_at": "2026-12-24T15:10:02.000Z"
  },
  "hardware": {
    "gpu_name": "NVIDIA GeForce RTX 5070",
    "vram_total_mib": 12227,
    "vram_used_mib": 1698,
    "vram_free_mib": 10246,
    "gpu_temp_c": 51,
    "gpu_util_pct": 0,
    "ram_total_mib": 32597,
    "ram_free_mib": 16588,
    "disks": [
      {
        "role": "app_data",
        "path": "E:\\Local-AI\\data",
        "total_bytes": 1000203087872,
        "free_bytes": 864297680896,
        "free_pct": 86.41
      },
      {
        "role": "system_os",
        "path": "C:\\",
        "total_bytes": 498216206336,
        "free_bytes": 142120468480,
        "free_pct": 28.53
      }
    ]
  },
  "queue_summary": {
    "queued": 0,
    "running": 0,
    "cancelling": 0,
    "succeeded_24h": 12,
    "failed_24h": 0,
    "open_reports": 0,
    "active_user_sessions": 2
  },
  "model_metrics": [
    {
      "id": "mock-sdxl-v1",
      "display_name": "SDXL Studio Preview (Mock)",
      "backend": "mock",
      "enabled": true,
      "sha256_verified": true,
      "min_free_vram_mib": 0,
      "jobs_count": 12,
      "avg_duration_ms": 820,
      "failure_rate_pct": 0.0
    }
  ],
  "recent_audit_events": [
    {
      "id": 1,
      "event_type": "ADMIN_LOGIN_SUCCESS",
      "actor_role": "admin",
      "client_ip": "127.0.0.1",
      "target_type": "session",
      "target_id": "550e...",
      "metadata": {},
      "created_at": "2026-12-24T15:05:00.000Z"
    }
  ]
}
```

### 9.4 Frontend SPA UX & Component Specification (`frontend/src/`)

1. **Zero External Network Dependencies**:
   - All CSS, SVG icons, and fonts (system modern stack: `Inter, Segoe UI, system-ui, -apple-system, sans-serif`) are bundled locally. **Zero Google Fonts, zero external CDNs, zero third-party analytics.**
   - Mobile-first responsive layout (`360px` phone through `2560x1440` desktop) with dark studio theme, high-contrast status pills, and touch-friendly controls (`>= 44px` hit targets).
2. **Views & Interactive Flows**:
   - **Global Top Bar (`Layout.tsx`)**:
     - App title + `"Home Wi-Fi / LAN Only"` privacy shield pill.
     - Prominent **`[MOCK MODE]`** amber badge whenever `health.mock_mode === true`.
     - Live queue status badge (`Idle` / `1 Running • N Queued` / `Paused: Gaming Mode` / `Paused: Low Disk`) toggling `QueueDrawer`.
     - Navigation tabs: **Generate (Phase 1)**, **Image Edit (Phase 2 Gate)**, **Short Video (Phase 3 Gate)**, and **Admin Console** (visible when `role === "admin"` or via `"Admin Login"` switch).
   - **Login Gate & Privacy/AUP Modal (`LoginView.tsx`, `PrivacyAupModal.tsx`)**:
     - Calls `GET /api/auth/csrf` on mount to obtain pre-auth CSRF token.
     - Tabs for **Passcode / Invite Code** (`POST /api/auth/login`) and **Admin Operator** (`POST /api/auth/admin/login`).
     - Inline link + first-login modal showing the **Local Privacy & Acceptable-Use Notice** (explaining local-only RTX 5070 processing, 24h input / 48h output auto-deletion, private per-session outputs, prohibited severe-harm content, and PC operator ownership).
   - **Phase 1 Studio Generate View (`GenerateView.tsx`)**:
     - Model selector (auto-populated from `GET /api/models`), Prompt textarea (`1500`-char live counter), collapsible Negative Prompt (`1000`-char counter), allowed Resolution preset selector, Steps slider (`1..max_steps`), CFG Guidance slider, optional Seed input (`Random` toggle + `"Reuse Seed"` action), and `"Single-GPU Queue: 1 job runs at a time"` notice.
     - Live Result Stage + Session Gallery grid (rendering fast 384px WebP `/thumb` images, click-to-open full PNG `/output`, one-click **Download PNG**, **Cancel** for `QUEUED`/`RUNNING`, **Delete My Job & Files** (`DELETE /api/jobs/{id}`), and **Report / Quarantine** (`POST /api/jobs/{id}/report`)).
   - **Phase 2 Image Edit View (`EditPreviewView.tsx`)**:
     - Displays Phase 2 hardware/license gate status (`ENABLE_PHASE2_EDIT`) AND includes a live **Upload Sanitizer Test Bench** calling `POST /api/jobs/validate-upload` so users/testers on phones and laptops can test drag-and-drop/camera image validation, EXIF stripping, and dimension checks immediately in Phase 1.
   - **Phase 3 Video Locked Card (`VideoLockedView.tsx`)**:
     - Clearly communicates why short video is locked pending RTX 5070 `10.0 GiB` usable VRAM repeatable benchmark & thermal sign-off (no fake broken submit button).
   - **My Session Jobs & Queue Drawer (`QueueDrawer.tsx`)**:
     - Polls `GET /api/queue/status` and `GET /api/jobs` every `1.5s` while any session job is `SUBMITTED`/`VALIDATING`/`QUEUED`/`RUNNING`/`CANCELLING` (backing off to `10s` when idle). Displays progress bar, queue position, and remaining daily/queue quota counters.
   - **Admin Operations Console (`AdminView.tsx` & `StepUpModal.tsx`)**:
     - Live hardware cards: RTX 5070 VRAM bar (`used / 12,227 MiB`, highlighting `10,246 MiB` usable ceiling), GPU temperature & utilization, RAM free, `E:` NVMe free space & `20% / 15%` watermark indicator, and Worker lease/sleep-lock state.
     - Operational toggles: **Pause / Resume Queue**, **Owner Gaming Mode** switch, **Model Enable/Disable + SHA-256 status**, and **Invite Code Manager**.
     - Step-up protected operations (`StepUpModal` prompts for Admin password via `POST /api/admin/step-up` whenever `admin_stepup_until` is expired): **Revoke All User Sessions**, **Purge Expired Files Now**, **Online SQLite Backup**, **Quarantine Reports Review (`Purge` / `Dismiss`)**, and **Emergency Shutdown**.

---

## 10. Verification & Automated Test Plan (`backend/tests/`)

Phase 1 implementation is NOT complete until `E:\Local-AI\.venv\Scripts\python.exe -m pytest backend/tests -v` passes **100%** with zero warnings/errors across all 10 test modules below:

| Test Module (`backend/tests/`) | Covered `original_plan.md` §11 & Neon Findings | Mandatory Test Cases |
| :--- | :--- | :--- |
| `test_config_startup.py` | **#3, #4, #12, #13** | • `DEV_LOOPBACK_HTTP` refuses `BIND_HOST=0.0.0.0` or `192.168.1.192`.<br>• `LAN_HTTPS` refuses missing TLS cert/key unless `TRUST_LOCAL_PROXY=True` on `127.0.0.1`.<br>• `COMFYUI_BASE_URL` with non-loopback host (`192.168.1.50`) fails closed at startup.<br>• Invalid watermark ordering (`RESUME <= HARD_STOP`) or `DEFAULT_MIN_FREE_VRAM_MIB > 9500` fails closed. |
| `test_pki_generator.py` | **#4** | • `scripts/generate_local_pki.py` generates valid Root CA (10y) + ECDSA P-256 leaf cert.<br>• Verifies leaf signature against Root CA, validity **`365` days** (`<= 397` Apple cap), `CA=False`, and exact SAN presence (`192.168.1.192`, `127.0.0.1`, `::1`, `localhost`, `bera`, `bera.local`, `ai-studio.home.arpa`). |
| `test_security_middleware.py` | **#4, #5** | • Rejects missing `Host`, duplicate `Host` headers, unknown `Host`, and trailing-dot `ai-studio.home.arpa.` with `400`.<br>• Rejects `POST`/`DELETE` with missing `Origin`+`Referer`, `Origin: null`, or foreign `Origin` with `403`.<br>• Rejects `POST` without `X-CSRF-Token` or mismatched token (`403`), including on `/api/auth/login` (login CSRF defense); verifies `GET /api/auth/csrf` clears stale/revoked session cookies and returns `200 OK` (`authenticated: false`).<br>• Ignores spoofed `X-Forwarded-For: 127.0.0.1` from non-loopback peer; uses rightmost hop and rejects duplicate `X-Forwarded-Proto`/`X-Forwarded-Host` (`400`) when `TRUST_LOCAL_PROXY=True` on loopback.<br>• Verifies `__Host-` + `Secure=True` + `SameSite=Lax` cookies in `LAN_HTTPS` vs `Secure=False` + `SameSite=Lax` in `DEV_LOOPBACK_HTTP`. |
| `test_auth_and_ratelimit.py` | **#5, #6** | • `scrypt` verification, user passcode (`>= 8`) vs admin password (`>= 12`, unequal) rules, fail-closed `503` before credentials exist.<br>• Session token & CSRF token BOTH rotate on login (`old session` immediately `401`).<br>• Invite code login, max-uses enforcement, and revocation.<br>• Non-loopback LAN IP hits `429` + `Retry-After` on 5th failed login while `127.0.0.1` owner login still succeeds immediately.<br>• Session A accessing/cancelling/deleting/downloading Session B's UUID job gets `404` (never `403`).<br>• Destructive admin routes fail `403 ADMIN_STEPUP_REQUIRED` without step-up and succeed within 300s of `POST /api/admin/step-up`. |
| `test_media_pipeline.py` | **#7** | • Streaming reader aborts `> MAX_UPLOAD_BYTES` with `413` before reading full stream.<br>• Rejects SVG, HTML, GIF, EXE, and extension-spoofed `.png` containing HTML (`415`).<br>• Rejects decompression bomb (`width * height > MAX_IMAGE_PIXELS`) and animated WebP / APNG (`422`).<br>• Applies `exif_transpose` on rotated JPEG and proves EXIF GPS/camera tags & PNG `tEXt` chunks are 100% stripped from saved UUID file.<br>• Verifies `nosniff`, `Cache-Control: private, no-store`, and `CSP: default-src 'none'; sandbox` on `/output` and `/thumb`. |
| `test_safety_and_quarantine.py` | **#8** | • Severe-harm prompts (including zero-width / Unicode NFKC obfuscations) fail `422 SAFETY_POLICY_VIOLATION` with `expires_at` set.<br>• Verifies raw rejected prompt is NEVER persisted in `jobs.prompt`, `audit_events`, or log files.<br>• `POST /api/jobs/{id}/report` transitions `SUCCEEDED -> QUARANTINED`, blocks owner/user download (`404`), permits Admin `/output` & `/thumb` inspection, and allows Admin step-up `PURGE` or `DISMISS`. |
| `test_job_state_and_quotas.py` | **#1, #3, #10** | • Invalid schema or disabled/unknown `model_id` fails pre-insert (`422`) with zero `jobs` rows created.<br>• Exercises all 12 job states and rejects illegal state transitions.<br>• Enforces `PER_SESSION_QUEUED_JOBS`, `GLOBAL_MAX_QUEUED_JOBS`, and `PER_SESSION_DAILY_JOBS` atomically under concurrent submissions.<br>• End-to-end `MockInferenceBackend` execution generates watermarked `[MOCK MODE]` PNG + 384px WebP thumb (`<output_uuid>.png`/`.webp`) and transitions `QUEUED -> RUNNING -> SUCCEEDED`. |
| `test_comfyui_backend_and_cancel.py` | **#2, #9, #11** | • `WorkflowSpec` dict patching handles prompts containing quotes, newlines, and JSON metacharacters safely without corrupting structure.<br>• Mocked loopback ComfyUI HTTP/WS server verifies: immediate `comfy_prompt_id` DB commit, WS disconnect fallback to HTTP `/history` polling, PNG metadata stripping on ingest, ComfyUI `output/` file deletion, and `POST /history` `{"delete": [id]}` call.<br>• Race-free cancellation: verifies API never calls ComfyUI; worker deletes pending job via `POST /queue`, and calls `POST /interrupt` ONLY when `comfy_prompt_id` matches `queue_running`, setting `expires_at` and waiting for queue drain before `CANCELLED`. |
| `test_worker_reconciliation_and_reaper.py` | **#10, #14** | • Startup reconciliation covers all 8 crash rows in §8.7 (including stale `>120s` `SUBMITTED`/`VALIDATING`, `comfy_prompt_id=NULL`, finished in `/history`, still in `/queue`, missing/orphaned, `CANCELLING`) with **zero duplicate `POST /prompt` calls**.<br>• Retention reaper expires `SUCCEEDED`/`FAILED`/`FAILED_VALIDATION`/`CANCELLED`/`QUARANTINED` jobs past TTL, scrubs `prompt='[EXPIRED]'` & `negative_prompt=NULL`, survives simulated Windows `PermissionError` (`WinError 32`) by incrementing `purge_retry_count`, and completes `files_purged=1` once file lock releases. |
| `test_admin_and_telemetry.py` | **#11, #12, #14** | • Combined disk watermark hysteresis across `E:` (`20% / 15% / 16%`) and `C:` `%SystemDrive%` (`20 / 10 / 11 GiB`, `DISK_LOW_SYSTEM_DRIVE`).<br>• Gaming Mode enable triggers worker one-shot ComfyUI `POST /free` model unload (`gaming_vram_freed=1`).<br>• NVML low effective VRAM sets transient `vram_deferred=1` (`GPU_BUSY_EXTERNAL_APP`) without setting `queue_paused=1`, and **auto-resumes** once free VRAM recovers.<br>• Multi-artifact `model_artifacts` SHA-256 verification under `MODELS_DIR` disables model on any corrupt/missing component (`checkpoint`/`vae`/`lora`/`unet`/`clip`).<br>• `shutdown_requested` IPC triggers worker ComfyUI interrupt + `/free` + clean exit, and online SQLite `.backup()` produces an integrity-verified WAL snapshot. |

