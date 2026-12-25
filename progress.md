# Local AI Studio — Project Progress

> **For incoming AI sessions / other accounts:** Read this file and [`docs/final_stack_decisions.md`](docs/final_stack_decisions.md) first before making changes. Keep this file up to date after every milestone per [`GEMINI.md`](GEMINI.md).

**Last updated:** 2026-12-25 15:40 (+07:00)
**Repo:** `E:\Local-AI` (local Git, branch `main`, latest code commit `6853cbe`)
**Workspace rules:** Single-agent sequential work (no parallel multi-agent tasks, no mandatory independent Helium review gate). Minimal, "good enough to use" testing. **Strictly drive `E:` only** — do NOT store models, runtimes, or temp caches on `C:`.

---

## 1. Host Environment (`BERA`)
- **OS:** Windows 11 Pro (AC Sleep disabled)
- **GPU:** RTX 5070 12 GB (~10 GiB VRAM free at idle)
- **RAM:** 32 GB DDR5-4800
- **SSDs:**
  - `E:` — **KIOXIA EXCERIA PLUS G3 1 TB NVMe PCIe 4.0** (primary drive for ALL models, runtimes, DB, temp)
  - `C:` — **WD_BLACK SN770 500 GB NVMe** (OS only; user requested keeping AI files strictly on `E:`)
- **LAN IP:** `192.168.1.192`
- **Tools:** Python `3.15.1` (venv at `E:\Local-AI\.venv`), Node `v24.22.1` (`npm.cmd` required because PowerShell blocks `npm.ps1`; use `powershell -ExecutionPolicy Bypass -File ...` for `.ps1`), Git `2.56.1`, Chrome & Edge installed locally.
- **ComfyUI Portable:** `E:\Local-AI\runtimes\comfyui\ComfyUI_windows_portable`
  - Verified: ComfyUI **`0.50.0`**, embedded Python **`3.13.14`**, PyTorch **`2.14.1+cu130`**, CUDA `True`, `sm_120` supported.
  - Native nodes verified in `nodes_qwen.py`: `TextEncodeQwenImage21` (single node outputting `(positive, negative, 64-ch latent)`), `QwenImage21Cache`.

## 2. Locked Stack & Active Runtime Architecture
Authoritative doc: [`docs/final_stack_decisions.md`](docs/final_stack_decisions.md)
- **Image (gen + edit):** ComfyUI `0.50.0` (`127.0.0.1:8188` only) + **Qwen-Image 2.1 Turbo (int8)** (`8` steps default).
- **Chat:** **Qwen4-35B-A3B `UD-IQ4_XS`** via **Strata `v0.2.42`** (`strata-q4-lite 0.1.94` CUDA 13 engine at `E:\Local-AI\runtimes\strata\q4_lite_engine\strata.exe`, `127.0.0.1:8190` only).
- **Single-GPU symmetric unloading:**
  - `CHAT → IMAGE`: Worker calls Strata `POST http://127.0.0.1:8190/v1/unload` (frees ~15–18 GiB RAM + ~10 GiB VRAM immediately) before ComfyUI runs.
  - `IMAGE → CHAT`: Chat router calls ComfyUI `POST http://127.0.0.1:8188/free` first before checking RAM headroom.
  - Strata profile has `lazy_load: true` and `idle_unload_s: 600`.
- **Active `.env` settings (`E:\Local-AI\.env`, gitignored):**
  - `INFERENCE_BACKEND=comfyui`, `ENABLE_CHAT_PHASE15=true`, `ENABLE_PHASE2_EDIT=true`, `COMFYUI_URL=http://127.0.0.1:8188`, `CHAT_BACKEND_URL=http://127.0.0.1:8190`.
- **Services verified live at handover:**
  - `127.0.0.1:8000` — FastAPI Studio (daemon)
  - `127.0.0.1:8188` — ComfyUI `0.50.0` (loopback only)
  - `127.0.0.1:8190` — Strata `qwen4-35b-a3b-ud-iq4_xs` (`32,768` ctx, `E:` NVMe offload, loopback only)
  - `[::]:8443` — Caddy HTTPS LAN proxy (`https://192.168.1.192:8443 -> 127.0.0.1:8000`)

## 3. Completed Work (All Verified, `pytest` 12/12 Passed)
- [x] **Phase 1 Core Studio:** FastAPI + SQLite WAL (`E:\Local-AI\data\studio.db`) + Worker + React/Vite dark responsive UI (`frontend/dist/`). Auth (`scrypt`, session rotation, CSRF, rate limit, 5m admin step-up), user + admin credentials set.
- [x] **3 Qwen-Image 2.1 Turbo (int8) models downloaded (~16.10 GiB)** into `E:\Local-AI\models\` (SHA-256 recorded in `studio.db`) & **tested end-to-end by user on RTX 5070**:
  - `vae/qwen_image_2.1_vae_bf16.safetensors` (`675,509,688` B, SHA-256 `bb21f7473051e1ac368515dd3f2e15cd44d7a11748ee8823e1ddca3e4876b7c9`)
  - `diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors` (`7,256,787,829` B, SHA-256 `8144a0182964aa8403ad6dbc011db837304167d235161b9aabaa8532e967314c`)
  - `text_encoders/qwen3vl_8b_int8_convrot.safetensors` (`9,350,798,360` B, SHA-256 `8bfd0f6e12abf2d2d697ecc888e5e90b0d6741d6708f05799f53afa560452e8f`)
- [x] **Strata `v0.2.42` + 2 `Qwen4-35B-A3B UD-IQ4_XS` shards (~29.84 GiB) downloaded, prepared & tuned** (`E:\Local-AI\models\llm\Qwen4-35B-A3B-UD-IQ4_XS\`, `mtp-rt` draft layer `--spec 3`, `INT8 KV`, `--kv-grow`, `--vram-reserve-mib 512`, `--pool-affinity measure`):
  - `00001-of-00002.gguf` (`20,516,282,464` B, SHA-256 `9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832`)
  - `00002-of-00002.gguf` (`11,520,258,240` B, SHA-256 `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4`)
  - **Benchmarks on `BERA`:**
    - Default baseline: `32.2 tok/s`
    - Aggressive RAM (`--ram-keep-gib 4`): `95.9 tok/s` warm (but left only `0.5–0.8 GiB` RAM free)
    - **Active `E:` NVMe Offload default (`--ram-keep-gib 12 --conversation-cache-mib 0 --adapt-async 1`):** **`40.5 tok/s` warm** (`36.2 tok/s` cold, 100% lossless `UD-IQ4_XS`), keeps **`12.06 GiB` RAM free (`62%` RAM)**!
    - After `POST /v1/unload`: RAM immediately returns to **`20.36 GiB` free (`36%` RAM)**.
- [x] **100% Drive `E:` Isolation:** moved `q4_lite` engine out of `C:\Users\r4ind\AppData\Local\Strata` to `E:\Local-AI\runtimes\strata\q4_lite_engine` (cleaned `C:` folder), pinned all `TEMP`/`TMP`/Browser-Use Chrome profiles & workspaces to `E:\Local-AI\data\temp\`.
- [x] **ChatGPT-Style Chat Experience (`ChatView.tsx` + `MarkdownMessage.tsx` + `MemoryDrawer.tsx`):**
  - Multi-conversation sidebar (`+ New Chat`, auto-title, rename, delete, mobile toggle).
  - Safe Markdown (`marked` + `DOMPurify`) with per-block Copy Code buttons + per-message Copy.
  - Real SSE token streaming (`POST /api/chat/stream`), **Enter to send / Shift+Enter newline**, **Stop** (`AbortController`), **Regenerate**, collapsible **Thinking/Reasoning** (`reasoning_content`), per-conversation **System Prompt**.
  - **In-chat image gen (`/img <prompt>` or `🎨 Image`)** + **Phase 2 image edit (`img2img`, `ENABLE_PHASE2_EDIT=true`)** rendered inline in chat bubbles.
  - **File attachments (`POST /api/chat/extract-file`):** `.pdf` (`pypdf`) + text/code files injected into context.
- [x] **Default-On Web Search + Smart Query Planner + Autonomous `Browser-Use` (`1.0.12`):**
  - **Default-on fast Web** with **Smart Query Planner** (`plan_web_queries` via local Qwen4): reads attached files/chat context to generate targeted search queries (e.g. from `plan.md`) and skips web search (`NONE`) for offline coding/math/greetings.
  - **`🧭 Browser-Use` toggle (`/browse <task>`):** headless local Chrome (`kind="chromium"`, SSRF-blocked, `ANONYMIZED_TELEMETRY=false`) driven by local Qwen4 (live-verified: 4 steps / 16s).
  - **Auto-suggestion banner:** detects JS-blocked/empty static web fetches and shows a 1-click **`🧭 Bật Browser-Use & thử lại`** button.
- [x] **Persistent Memory (`claude-mem` SQLite FTS5 style) + Strict Per-User Isolation (`owner_key`):**
  - Default-on automatic memory (UI checkbox removed; `🧠 Memory` drawer kept for search/pin/add/delete/`✨ Distill This Chat`).
  - `memory_observations` + `memory_observations_fts` (BM25 progressive disclosure), `<private>...</private>` redaction, `/remember` + auto-capture.
  - Strictly isolated by `owner_key` across `sessions`, `chat_conversations`, `chat_messages`, and `memory_observations`:
    - `admin` → `owner_key='admin'` (syncs across PC & phone logins, invisible to guests).
    - Each Invite → `owner_key='invite:<id>'` (private per invite).
    - Shared Passcode → `owner_key='session:<sid>'` (isolated per browser session).
- [x] **HTTPS LAN Proxy:** portable `caddy.exe` (`v2.11.9`) & `mkcert.exe` (`v1.4.4`) in `E:\Local-AI\runtimes\tools\`, TLS cert in `E:\Local-AI\data\certs\` (valid until `2029-03-25`), `scripts/Caddyfile` + `scripts/start_https_proxy.ps1` validated & running on `:8443`.
- [x] **Tests:** `backend/tests/test_smoke.py` (**12/12 passed**, including min/max input & 16K context bounds, SSE streaming, conversations, FTS5 memory, SSRF guard, Query Planner, and per-user isolation).

## 4. Planned Next Direction / Open Options (for Next AI Account)
1. **Option A — Try installing Open WebUI (`open-webui/open-webui`) on `E:` alongside existing models (User asked about this right before switching accounts):**
   - **Can reuse BOTH already-downloaded models directly (zero re-download):**
     - OpenAI API connection → `http://127.0.0.1:8190/v1` (model `qwen4-35b-a3b-ud-iq4_xs`, arbitrary API key).
     - ComfyUI Image Engine → `http://127.0.0.1:8188` (export/import the verified `TextEncodeQwenImage21` + `QwenImage21Cache` workflow JSON from `backend/app/worker/backends/comfyui_backend.py`).
   - **Critical constraints on `BERA`:**
     - **Do NOT use Docker Desktop / WSL2** (eats 4–8 GiB RAM and writes to `C:` by default).
     - **Install strictly on `E:`** (e.g. `E:\Local-AI\runtimes\open-webui\.venv`, `DATA_DIR=E:\Local-AI\data\open-webui`, `TEMP`/`TMP` on `E:\Local-AI\data\temp`).
     - **Python version caveat:** System Python is `3.15.1`; Open WebUI dependencies (`chromadb`, `onnxruntime`, etc.) typically require **Python `3.11` or `3.12`** — install a portable Python 3.12 (or `uv python install 3.12` targeted to `E:`) before `pip install open-webui`.
     - **12 GB VRAM sharing caveat:** Open WebUI does NOT natively trigger Strata `POST /v1/unload` ↔ ComfyUI `POST /free`. Either lower `idle_unload_s` in `strata-qwen4-35b-a3b-ud-iq4_xs.json` (e.g. `60–120s`) or add a small Open WebUI Function/Filter/Tool to call `/v1/unload` and `/free` before switching between Chat and Image.
     - **Browser-Use caveat:** Open WebUI has built-in Web Search, not Browser-Use; connecting `browser-use` requires wiring an MCP server if desired.
2. **Option B — Continue enhancing custom Local AI Studio (`E:\Local-AI`):**
   - Phone LAN test at `https://192.168.1.192:8443` + confirm ports `8188` and `8190` are unreachable from LAN.
   - Optional: add named local `username + password` accounts (if multiple regular users need persistent history/memory without Invite Codes).
   - Optional: add Windows Pagefile on `E:` (`16–24 GB`) for extra commit headroom.
   - Optional: add Vision (`mmproj-BF16.gguf` ~0.9 GB) to Strata if user wants Qwen4 to inspect uploaded photos directly in Chat.

## 5. Quick Commands (Always use `-ExecutionPolicy Bypass` & `npm.cmd`)
```powershell
# Backend tests (12/12)
cd E:\Local-AI\backend
E:\Local-AI\.venv\Scripts\python.exe -m pytest -v

# Build frontend
cd E:\Local-AI\frontend
npm.cmd run build

# Start all local services (each in its own terminal, all pinned to E:)
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\start_comfyui_safe.ps1
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\start_strata.ps1
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\start_studio.ps1 -Backend comfyui
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\start_https_proxy.ps1
```
