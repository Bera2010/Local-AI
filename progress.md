# Local AI Studio — Project Progress

> **For incoming AI sessions / other accounts:** Read this file and [`docs/final_stack_decisions.md`](docs/final_stack_decisions.md) first before making changes. Keep this file up to date after every milestone.

**Last updated:** 2026-12-25
**Repo:** `E:\Local-AI` (local Git, branch `main`, initial commit `aded319`)
**Workspace rules:** Single-agent sequential work (no parallel multi-agent tasks, no mandatory independent Helium review gate). Minimal, "good enough to use" testing.

---

## 1. Host Environment (`BERA`)
- **OS:** Windows 11 Pro (AC Sleep disabled)
- **GPU:** RTX 5070 12 GB (~10 GiB VRAM free at idle)
- **RAM:** 32 GB DDR5-4800 (~16.2 GiB free at idle)
- **Disk:** `E:` drive (~805 GiB free at audit time)
- **LAN IP:** `192.168.1.192`
- **Tools:** Python `3.15.1` (venv at `E:\Local-AI\.venv`), Node `v24.22.1` (`npm.cmd` required because PowerShell blocks `npm.ps1`), Git `2.56.1`
- **ComfyUI Portable:** `E:\Local-AI\runtimes\comfyui\ComfyUI_windows_portable`
  - Verified: ComfyUI **`0.50.0`**, embedded Python **`3.13.14`**, PyTorch **`2.14.1+cu130`**, CUDA available, `sm_120` supported.
  - Native nodes verified in `nodes_qwen.py`: `TextEncodeQwenImage21`, `QwenImage21Cache`.

## 2. Locked Stack Decisions
Authoritative doc: [`docs/final_stack_decisions.md`](docs/final_stack_decisions.md) (supersedes conflicting parts of `implementation_spec.md` and `comfyui_and_lan_runbook.md`).
- **Image (gen + edit):** ComfyUI Portable `0.50.0` (`127.0.0.1:8188` only) + **Qwen-Image 2.1 Turbo (int8)** (`8` steps default; base int8 25 steps optional; prompt enhancer disabled).
- **Chat (Phase 1.5):** **Qwen4-35B-A3B `UD-IQ4_XS`** via **Strata** (`INT8 KV`, `MTP` on, PLE table on RAM/NVMe, 2 GiB VRAM reserve, start at 8K–32K context).
- **Single-GPU sharing:** One workload at a time (`IMAGE` or `CHAT`) on a shared queue with ComfyUI `POST /free`, idle timeout, and RAM/commit watchdogs.
- **No legal/regulatory tracking** (user removed Vietnam legal items).

## 3. Completed Work
- [x] Planning, host audit, and locked stack decisions (`docs/`).
- [x] Project directory layout (`backend/`, `frontend/`, `scripts/`, `models/`, `data/`, `workflows/`).
- [x] Python `.venv` created and dependencies installed (`fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `httpx`, `pillow`, `python-multipart`, `pytest`).
- [x] FastAPI backend + SQLite WAL (`backend/app/`):
  - Config (`config.py`) enforcing loopback-only `comfyui_url` & `chat_backend_url`.
  - Schema (`schema.sql`) with `system_state.gpu_mode` (`IMAGE`/`CHAT`), `auth_credentials`, `invites`, `sessions`, `models`, `model_artifacts`, `jobs`, `content_reports`, `audit_events`.
  - Security: `Host` allowlist, `Origin` check, pre-auth/post-auth CSRF, scrypt hashing, session rotation, rate limiting, 5m admin step-up.
  - Routers: `/api/health`, `/api/auth/*`, `/api/models`, `/api/queue/status`, `/api/jobs/*`, `/api/admin/*`.
  - Admin CLI (`backend/app/cli.py`): `init-db`, `set-credentials`, `create-invite`, `backup-db`.
- [x] Worker (`backend/app/worker/`):
  - `MockInferenceBackend` (watermarked synthetic PNGs for immediate testing).
  - `ComfyUIBackend` (loopback `127.0.0.1:8188`, `TextEncodeQwenImage21`, output scrub + `/history` clear, `/interrupt`, `/free`).
  - Runner loop with heartbeat, Gaming Mode unload, atomic job claim, thumbnail generation.
- [x] Operational scripts (`scripts/`):
  - `extra_model_paths.yaml` (maps `E:/Local-AI/models`).
  - `start_comfyui_safe.ps1` (loopback `127.0.0.1:8188`, `--disable-auto-launch`).
  - `generate_local_cert.ps1` (mkcert / openssl / Windows self-signed fallback).
  - `start_studio.ps1` (launches Worker + FastAPI).
- [x] Frontend React + Vite + TypeScript (`frontend/`):
  - `LoginView`, `GenerateView`, `AdminView`, dark responsive layout.
  - Built cleanly via `npm.cmd run build` (`frontend/dist/`).
- [x] Minimal smoke tests (`backend/tests/test_smoke.py`): **6/6 passed** (mock lifecycle, cross-session isolation, cancel, upload validation, admin step-up/invite/backup, ComfyUI `QwenImage21Cache` + `TextEncodeQwenImage21` graph check, Phase 1.5 chat + `IMAGE`/`CHAT` switch, Phase 2 edit gate + upload-to-queue).
- [x] Local Git repo initialized on `main` with `.gitignore` and commits (`aded319`, `8ddaf5d`, `ae3f4c6`).
- [x] Created local `E:\Local-AI\.env` (gitignored) with random `CSRF_SECRET` and initialized `E:\Local-AI\data\studio.db`.
- [x] Verified exact `TextEncodeQwenImage21` and `QwenImage21Cache` signatures in ComfyUI `0.50.0` `nodes_qwen.py` and fixed `comfyui_backend.py` (single encode node outputting `(positive, negative, 64-ch latent)`, `CLIPLoader` `type=qwen_image`, `QwenImage21Cache` `int8`, optional `img2img` `LoadImage` wiring).
- [x] Verified upstream sources & licenses via web search:
  - `Comfy-Org/Qwen-Image-2.1`: license **`qwen-research`** (non-commercial/research), INT8 footprint **~16–17 GB** (`qwen_image_2.1_int8_convrot.safetensors` ~7.26 GB, `qwen3vl_8b_int8_convrot.safetensors` ~9.35 GB, `qwen_image_2.1_vae_bf16.safetensors` 676 MB).
  - `Strata`: **MIT** license, **OpenAI-compatible** HTTP API (`/v1/chat/completions`, bind to `127.0.0.1:8190` in Studio). `Qwen4-35B-A3B`: **Apache 2.0**.
- [x] Phase 1.5 Chat scaffold (`backend/app/worker/backends/chat_backend.py`, `backend/app/routers/chat.py`, `frontend/src/views/ChatView.tsx`, `chat_messages` table): `MockChatBackend` + `StrataChatBackend`, session-private history, RAM/commit watchdog (refuse start < 7.5 GiB RAM, stop < 5 GiB RAM or < 2 GiB commit), automatic `IMAGE`↔`CHAT` GPU mode switching (`ComfyUI /free` before chat; worker switches back to `IMAGE` for queued jobs).
- [x] **3 Qwen-Image 2.1 Turbo (int8) model files downloaded (~16.10 GiB total)** into `E:\Local-AI\models\` and hashes recorded in `studio.db`:
  - `vae/qwen_image_2.1_vae_bf16.safetensors` (`675509688` B, SHA-256 `bb21f7473051e1ac368515dd3f2e15cd44d7a11748ee8823e1ddca3e4876b7c9`)
  - `diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors` (`7256787829` B, SHA-256 `8144a0182964aa8403ad6dbc011db837304167d235161b9aabaa8532e967314c`)
  - `text_encoders/qwen3vl_8b_int8_convrot.safetensors` (`9350798360` B, SHA-256 `8bfd0f6e12abf2d2d697ecc888e5e90b0d6741d6708f05799f53afa560452e8f`)
- [x] **Strata `v0.2.42` downloaded, SHA-256 verified, and extracted** into `E:\Local-AI\runtimes\strata\{control,engine}` (CUDA 13 engine `strata.exe` for RTX 5070). Server Python deps (`jinja2`, `pyyaml`, `regex`, `psutil`, `requests`, `numpy`) installed into `E:\Local-AI\.venv`.
- [x] **2 Qwen4-35B-A3B `UD-IQ4_XS` GGUF shards downloaded (~29.84 GiB total)** into `E:\Local-AI\models\llm\Qwen4-35B-A3B-UD-IQ4_XS\` and verified by `strata.py scan` (`can start`):
  - `Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf` (`20516282464` B, SHA-256 `9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832`)
  - `Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf` (`11520258240` B, SHA-256 `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4`)
- [x] `ENABLE_CHAT_PHASE15=true` set in local `E:\Local-AI\.env`; `scripts/strata_qwen4.json` and `scripts/start_strata.ps1` added (loopback `127.0.0.1:8190`).
- [x] **HTTPS LAN proxy ready:** downloaded portable `caddy.exe` (`v2.11.9`) & `mkcert.exe` (`v1.4.4`) into `E:\Local-AI\runtimes\tools\`, generated `data\certs\studio.crt` + `studio.key` (valid until `2029-03-25` for `localhost`, `127.0.0.1`, `192.168.1.192`), validated `scripts/Caddyfile`, added `scripts/start_https_proxy.ps1`.
- [x] Local credentials configured by user (`admin` and `user`).

- [x] **Real ComfyUI + Qwen-Image 2.1 Turbo tested end-to-end by user** (first image generated successfully on RTX 5070).
- [x] **Strata `Qwen4-35B-A3B UD-IQ4_XS` tuned & verified** on `127.0.0.1:8190` (`strata-q4-lite 0.1.94` CUDA 13, `32,768` ctx, `INT8 KV`, `--kv-grow`, `--vram-reserve-mib 512`, `--resident-experts`, `--ram-keep-gib 8`, `--adapt-async 1`, `--spec 3`, `--pool-affinity measure`, `lazy_load: true`, `idle_unload_s: 600`):
  - **Before tuning:** `32.2 tok/s` decode (`8.98s` for 256 tokens).
  - **Aggressive (`--ram-keep-gib 4`):** `95.9 tok/s` warm, but dropped free RAM to `0.5–0.8 GiB` with desktop apps + ComfyUI open.
  - **`E:` NVMe Offload Mode (`--ram-keep-gib 12 --conversation-cache-mib 0 --adapt-async 1`, active default):** **`40.5 tok/s`** warm (`36.2 tok/s` cold, 100% lossless `UD-IQ4_XS`), keeps **`12.06 GiB` physical RAM free (`62%` RAM used!)** by streaming cold experts directly from `E:` (`KIOXIA EXCERIA PLUS G3` NVMe).
  - **100% Drive `E:` isolation:** moved `q4_lite` engine out of `C:\Users\r4ind\AppData\Local\Strata` into `E:\Local-AI\runtimes\strata\q4_lite_engine` (cleaned `C:` folder), and pinned `TEMP`/`TMP`/Browser-Use workspace & Chrome profile to `E:\Local-AI\data\temp\`.
  - **Symmetric unload verified (`POST /v1/unload` + ComfyUI `POST /free`):** unloading Strata drops RAM usage immediately back to **`20.36 GiB` free** (`36%` RAM). Worker now unloads Strata before ComfyUI image jobs, and Chat unloads ComfyUI before checking RAM headroom.
  - `scripts/start_strata.ps1` defaults to `-Mode ssd` (`--ram-keep-gib 12 --conversation-cache-mib 0`) and supports `-Mode fast` (`--ram-keep-gib 6`) or `-Mode auto`.
  - `INFERENCE_BACKEND=comfyui` and `ENABLE_CHAT_PHASE15=true` set in local `.env`.
- [x] **Min/max input & 16K context boundary tests PASSED live** (also fixed `safety.py` 2000-char cap that was blocking 2001–4000 char chat messages):
  - Chat `""`/`"   "`/`4001` chars → `422`; `1` char → `200`; `4000` chars → `200` (`2.37s`).
  - Image prompt/width/height/steps/upload min/max → all `422` out-of-range, `200` at bounds.
  - Strata `16,384` ctx: `23` tok (`1.05s`), `12,030` tok (`4.06s`, `56°C`, `10.0/12.2 GiB` VRAM, `8.92 GiB` RAM free), `22,023` tok → clean `400` with no crash.
- [x] **Default-On Web & Memory + Smart Browser-Use Suggestion + Per-User Isolation (`pytest` 12/12 passed):**
  - Removed `🌐 Web` and `Memory` toggles from Chat input bar — both run automatically by default, with a **Smart Web Query Planner** (`plan_web_queries` using local Qwen4 with `reasoning_effort="low"`, `max_tokens=300`) that reads attached files/context to decide whether web search is needed (`NONE` for offline coding/chat) and generates targeted search queries instead of searching raw Vietnamese sentences (live-verified on `plan.md`).
  - Kept **`🧭 Browser-Use`** as user toggle, plus automatic JS-block / empty-result detector emitting SSE `suggest_browser_use` with a **1-click `🧭 Bật Browser-Use & thử lại`** banner in `ChatView` (live-verified).
  - **Strict per-user isolation (`owner_key`):** added `owner_key` across `sessions`, `chat_conversations`, `chat_messages`, and `memory_observations` (migrated cleanly in `studio.db`):
    - `admin` → `owner_key='admin'` (syncs across PC & phone logins, isolated from all non-admins).
    - Each Invite → `owner_key='invite:<id>'` (isolated per invite).
    - Anonymous shared passcode → `owner_key='session:<sid>'` (isolated per browser session).
- [x] **Internet Access (`🌐 Web` + `🧭 Browser-Use 1.0.12`) & Persistent Memory (`🧠 claude-mem` FTS5) implemented & live-verified (`pytest` 12/12 passed):**
  - **Persistent Memory (`backend/app/memory_store.py`, `routers/memory.py`, `MemoryDrawer.tsx`):** SQLite FTS5 (`memory_observations` + `memory_observations_fts` BM25), progressive disclosure (pinned + top-5 FTS5 matches injected per turn), `<private>...</private>` redaction, `/remember` + auto-capture + `✨ Distill This Chat` via local Qwen4. Live cross-conversation recall verified (`7749`).
  - **Fast Web (`🌐 Web` / `/web`):** DuckDuckGo search + SSRF-safe `httpx`/`BeautifulSoup` page reader with clickable citations.
  - **Autonomous Chrome Agent (`🧭 Browser-Use` / `/browse`):** `browser-use 1.0.12` using local headless Chrome (`kind="chromium"`, `block_ip_addresses=True`, loopback/LAN domains prohibited, `ANONYMIZED_TELEMETRY=false`) driven by local Strata Qwen4 (`127.0.0.1:8190/v1`). Live verified: navigated `https://example.com` and executed DOM JS in 4 steps / 16s.
- [x] **ChatGPT-style Chat Upgrade (Gói 1–4) implemented, reviewed & live-verified (`pytest` 10/10 passed, live E2E passed):**
  - Multi-conversation sidebar (`chat_conversations` table + CRUD `/api/chat/conversations`, `+ New Chat`, auto-title, rename, delete, mobile toggle).
  - Safe Markdown rendering (`marked` + `DOMPurify`) with per-block **Copy** buttons on code blocks + per-message Copy button.
  - **Stop** generating (`AbortController`), **Regenerate**, collapsible **Thinking / Reasoning** `<details>` box (`reasoning_content` SSE events), and per-conversation **Custom Instructions (`system_prompt`)**.
  - **In-chat image generation (`/img <prompt>` or 🎨 toggle)** & **Phase 2 image edit (`img2img`, `ENABLE_PHASE2_EDIT=true`)** rendered inline inside chat bubbles (`POST /api/chat/attach-job`).
  - **File attachments (`POST /api/chat/extract-file`)** supporting `.pdf` (`pypdf`) and text/code files (`.txt`, `.md`, `.py`, `.js`, `.ts`, `.json`, `.csv`, etc.) injected cleanly into context.
  - **Admin GPU Unload (`POST /api/admin/gpu/unload`)** button added to `AdminView`.
- [x] **Chat SSE token streaming (`POST /api/chat/stream`) enabled & live-verified** (`29` chunks streamed live, TTFT `1.12s`, total `1.44s`; `ChatView.tsx` auto-scrolls & renders tokens live; RAM watchdog adjusted to `1.5 GiB` steady-state floor for Strata `--resident-experts`; `pytest` **9/9 passed**).
- [x] Chat UX updated: **Enter to send**, **Shift+Enter for newline** (`ChatView.tsx`, commit `9e1c8ed`).

## 4. Not Yet Done / Next Steps
1. **Verify `IMAGE` ↔ `CHAT` switch in browser UI** (chat, then generate an image, then chat again).
2. **Test HTTPS LAN from phone:**
   - Caddy is already listening on `:8443` (`https://192.168.1.192:8443`).
   - Test login + 1 job from phone and confirm port `8188` and `8190` are unreachable from LAN.
3. **Optional next features (if desired):**
   - Integrate `/img` (or tool calling) directly inside the Chat tab.
   - Enable Phase 2 Image Edit (`ENABLE_PHASE2_EDIT=true` + UI upload box).

## 5. Quick Commands
```powershell
# Run backend smoke tests
cd E:\Local-AI\backend
E:\Local-AI\.venv\Scripts\python.exe -m pytest -v

# Build frontend (use npm.cmd in PowerShell)
cd E:\Local-AI\frontend
npm.cmd run build

# Start Studio (mock mode)
E:\Local-AI\scripts\start_studio.ps1 -Backend mock

# Start ComfyUI safely (loopback only)
E:\Local-AI\scripts\start_comfyui_safe.ps1
```
