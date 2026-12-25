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
- [x] Minimal smoke tests (`backend/tests/test_smoke.py`): **4/4 passed** (includes mock lifecycle, cross-session isolation, cancel, upload validation, admin step-up/invite/backup, and ComfyUI `QwenImage21Cache` + `TextEncodeQwenImage21` graph check).
- [x] Local Git repo initialized on `main` with `.gitignore` and commits (`aded319`, `8ddaf5d`).
- [x] Created local `E:\Local-AI\.env` (gitignored) with random `CSRF_SECRET` and initialized `E:\Local-AI\data\studio.db`.
- [x] Verified exact `TextEncodeQwenImage21` and `QwenImage21Cache` signatures in ComfyUI `0.50.0` `nodes_qwen.py` and fixed `comfyui_backend.py` (single encode node outputting `(positive, negative, 64-ch latent)`, `CLIPLoader` `type=qwen_image`, `QwenImage21Cache` `int8`, optional `img2img` `LoadImage` wiring).

## 4. Not Yet Done / Next Steps
1. **Set login credentials & smoke-test live UI (Mock Mode):**
   - Run `python -m app.cli set-credentials --role admin` and `--role user` (`.env` and `studio.db` are already initialized).
   - Launch with `E:\Local-AI\scripts\start_studio.ps1 -Backend mock` and verify UI at `http://127.0.0.1:8000`.
2. **Real ComfyUI + Qwen-Image 2.1 Turbo:**
   - Download the 3 model files from `Comfy-Org/Qwen-Image-2.1` into `E:\Local-AI\models\{diffusion_models,text_encoders,vae}`:
     - `qwen_image_2.1_turbo_int8_convrot.safetensors`
     - `qwen3vl_8b_int8_convrot.safetensors`
     - `qwen_image_2.1_vae_bf16.safetensors`
   - Record SHA-256, file sizes, and license.
   - Run one end-to-end real image job (`-Backend comfyui`). (Note: `TextEncodeQwenImage21` emits a square latent for `txt2img`; if custom non-square `txt2img` ratios are needed, add a matching 64-ch empty latent or exported ComfyUI workflow JSON.)
3. **LAN HTTPS & Phone Test:**
   - Run `scripts/generate_local_cert.ps1` and reverse proxy (e.g. Caddy) on `:8443 -> 127.0.0.1:8000`.
   - Test login + 1 job from phone at `https://192.168.1.192:8443` and confirm port `8188` is unreachable from LAN.
4. **Phase 2 (Image Edit):**
   - Enable `ENABLE_PHASE2_EDIT=true` and wire `POST /api/jobs/edit` to the same Qwen-Image 2.1 checkpoint.
5. **Phase 1.5 (Chat — Qwen4-35B-A3B `UD-IQ4_XS`):**
   - Verify official Strata repo, license, local HTTP API, and `UD-IQ4_XS` GGUF source/SHA-256 before installing.
   - Add `ChatBackend` abstraction, `POST /api/chat`, `GET /api/chat/status`, `IMAGE`/`CHAT` switching via `/free`, idle timeout, and RAM/commit watchdog.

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
