# Local AI — Project Progress (Open WebUI + Strata + ComfyUI)

> **For incoming AI sessions / other accounts:** Read this file first before making changes. Keep this file up to date after every milestone per [`GEMINI.md`](GEMINI.md).

**Last updated:** 2026-12-26 00:13 (+07:00)
**Repo:** `E:\Local-AI` → `https://github.com/Bera2010/Local-AI` (branch `main` = **128K official**, branch `ctx-64k` = **64K baseline** at `50b8826`)
**Workspace rules:** Single-agent sequential work. **Strictly drive `E:` only** — no Docker Desktop/WSL2, no `C:` caches/temp/models.

---

## 1. Host Environment (`BERA`)
- **OS:** Windows 11 Pro (AC Sleep disabled)
- **GPU:** RTX 5070 12 GB (~10 GiB VRAM free at idle)
- **RAM:** 32 GB DDR5-4800
- **SSD (`E:`):** KIOXIA EXCERIA PLUS G3 1 TB NVMe (~730 GiB free) — holds ALL models, runtimes, DB, and temp files.
- **LAN IP:** `192.168.1.192`
- **PowerShell note:** Use `powershell -ExecutionPolicy Bypass -File ...` for `.ps1` scripts.

## 2. Clean Workspace Layout (`E:\Local-AI\`)
The custom Local AI Studio web app (`backend/`, `frontend/`, old `.venv`, `.env`, `studio.db`, duplicate `.7z`/`.tar.gz` archives) has been **removed** and replaced with **Open WebUI `0.14.3`**, keeping all downloaded models and hardened launchers:

```text
E:\Local-AI\
├── GEMINI.md
├── progress.md
├── .gitignore
├── docs\                        # Architecture & host audit notes
├── models\                      # Shared AI weights (strictly on E:)
│   ├── diffusion_models\        # qwen_image_2.1_turbo_int8_convrot.safetensors (7.26 GB)
│   ├── text_encoders\           # qwen3vl_8b_int8_convrot.safetensors (9.35 GB)
│   ├── vae\                     # qwen_image_2.1_vae_bf16.safetensors (676 MB)
│   ├── upscale_models\          # 2x/4x RealPLKSR DF2K fp16 (29.6 MB, for Krita Canvas)
│   ├── inpaint\                 # MAT_Places512_G_fp16.safetensors (125.3 MB, for Krita Canvas)
│   └── llm\Qwen4-35B-A3B-UD-IQ4_XS\  # 2 GGUF shards (29.84 GiB) + mmproj-BF16.gguf (861 MB, Vision)
├── runtimes\
│   ├── comfyui\ComfyUI_windows_portable\  # ComfyUI 0.50.0 (PyTorch 2.14.1+cu130, sm_120) + 4 Krita custom nodes + unload hook
│   ├── krita\                   # Krita 6.0.5 Portable (658 MB) + krita-ai-diffusion v2.0.1 plugin (in share/krita/pykrita)
│   ├── open-webui\              # Portable Python 3.12.16 + Open WebUI 0.14.3 (.venv)
│   ├── strata\                  # Strata v0.2.42 control + q4_lite_engine (CUDA 13) + prepared pack/MTP
│   └── tools\                   # caddy.exe (v2.11.9), mkcert.exe (v1.4.4), uv.exe (0.14.0)
├── data\
│   ├── certs\                   # studio.{crt,key} (bera.local + IP, valid until 2029-03-25), mkcert_ca/, public/rootCA.crt
│   ├── open-webui\              # Open WebUI SQLite DB, ChromaDB, uploads, hf_cache
│   ├── krita\                   # Krita appdata/localdata on E: (NTFS junctions from %APPDATA%\krita & %LOCALAPPDATA%\krita)
│   ├── caddy\                   # Caddy state on E:
│   ├── backups\                 # Weekly hot SQLite backups of webui.db, .webui_secret_key, certs (retains last 4)
│   ├── logs\                    # Rotated headless service logs (comfyui, strata, open_webui, caddy)
│   ├── reports\                 # Weekly update checker reports (update_report_latest.md)
│   ├── run\                     # Runtime PIDs & tray manager_settings.json (auto_stop_2h default OFF)
│   └── temp\                    # All TEMP/TMP pinned to E:
├── workflows\
│   ├── qwen_image_2_1_openwebui.json      # Verified ComfyUI 0.50.0 Qwen-Image 2.1 Turbo Create workflow
│   └── qwen_image_2_1_edit_openwebui.json # Verified ComfyUI 0.50.0 Qwen-Image 2.1 Turbo Image Edit workflow
└── scripts\
    ├── start_all.ps1            # Headless on-demand launcher (-ChatOnly, -OpenBrowser, -Notify, -ShowConsole)
    ├── stop_all.ps1             # Gracefully unloads Strata + ComfyUI (2s settle), stops process trees & warns on elevated PIDs
    ├── tray_manager.py          # Windows System Tray app (Start Full/Chat-Only, Stop All, 2h Auto-Stop toggle default OFF, Check Update)
    ├── start_tray.ps1           # Launches tray_manager.py hidden via pythonw.exe
    ├── check_updates.py         # Read-only update checker (Open WebUI, Strata, ComfyUI, Qwen LLM & Qwen-Image)
    ├── check_updates.ps1        # PowerShell wrapper for Weekly Update Checker
    ├── install_management.ps1   # Creates Start Menu + E:\Local-AI\Shortcuts\ + Weekly Task Scheduler job
    ├── notify_toast.ps1         # Zero-dependency Windows notification helper
    ├── start_comfyui_safe.ps1   # Loopback 127.0.0.1:8188 (HF/Torch/XDG caches + TEMP on E:)
    ├── start_krita.ps1          # Launches Krita 6.0.5 Portable on E:, auto-ensures ComfyUI :8188 is UP (Qwen-Image 2.1 Turbo Canvas)
    ├── start_strata.ps1         # Loopback 127.0.0.1:8190 (128K k8v4, HeadroomGiB=8, Vision CPU, LOCALAPPDATA on E:, ComfyUI before_load)
    ├── before_strata_load.py    # Strata before_load hook: calls ComfyUI /free and waits for VRAM + Windows Commit release
    ├── setup_pagefile_e.ps1     # 1-click Admin helper to add 24-32 GiB E:\pagefile.sys (raises Windows Commit Limit to ~64-72 GiB)
    ├── start_open_webui.ps1     # Loopback 127.0.0.1:3000 (pre-wired to Strata + ComfyUI + DDG + Memory ON)
    ├── start_https_proxy.ps1    # LAN HTTPS :8443 -> 127.0.0.1:3000 (TEMP + state on E:)
    ├── Caddyfile                # :8443 proxy with flush_interval -1 for SSE streaming
    ├── extra_model_paths.yaml
    ├── generate_local_cert.ps1  # mkcert CAROOT pinned on E:, issues bera.local + exports public/rootCA.crt
    ├── install_pc_cert.ps1      # 1-click installs E:\...\mkcert_ca\rootCA.pem into Windows Trusted Root store
    ├── ow_hooks\sitecustomize.py          # Auto-unloads Strata before ComfyUI + in-process Vietnamese Edge-TTS/gTTS (`edge://local`)
    ├── open_webui_office_tool.py          # Active Workspace Tool (`office_files`): Create & Edit Word/Excel + Create PowerPoint (.pptx)
    ├── open_webui_pc_control_tool.py      # Admin-Only Tool (`pc_system_control`): PC telemetry, VRAM unload, stop AI, shutdown/restart/sleep + cancel
    ├── open_webui_default_guard_filter.py # Active Global Filter: always-on native Web Search + Image Create/Edit + Code Interpreter + `office_files` on regular chat, locks Admin Control, 128K guard
    ├── comfyui_unload_strata_hook.py      # Tracked copy of ComfyUI custom_node auto-unloading Strata before /prompt
```

## 3. Active Stack & Verified Ports
| Service | Bind Address | Purpose / Settings |
| :--- | :--- | :--- |
| **Open WebUI `0.14.3`** | `127.0.0.1:3000` | Main UI (`vi-VN` default locale + 4 Vietnamese prompt cards, `enable_signup=false` admin-managed accounts, **Word/Excel/PowerPoint Tool (`office_files`) ON by default**, **Vietnamese Voice STT (`faster-whisper small` int8 CPU, 0 VRAM) & TTS (Edge-TTS `vi-VN-HoaiMyNeural`/`NamMinhNeural` + gTTS fallback, 0 VRAM)**, **Hybrid Search RAG (BM25+Semantic)**, **Web Search 5 results + `yt-dlp` YouTube**, **Native Auto-Compact** (`90K`/`105K`) + **128K Guard**, Memory ON by default, ComfyUI Qwen-Image 2.1 **Create & Edit** `steps=8`). |
| **Caddy HTTPS Proxy** | `:443`, `:8443` | `https://bera.local` (and `192.168.1.192` / `localhost` / `:8443`) → `127.0.0.1:3000` (`flush_interval -1`, state + `TEMP` on `E:`, serves public `/rootCA.crt` for iPhone/Android trust setup). |
| **Strata `v0.2.42`** | `127.0.0.1:8190` | `qwen4-35b-a3b-ud-iq4_xs` (`131,072` ctx / 128K, `--kv k8v4`, `--kv-grow`, auto KV-spill `--kv-resident 16384`, `--vram-reserve-mib 512`, **Vision ON (CPU `strata-vision.exe` + `mmproj-BF16.gguf`)**, `--resident-experts`, `STRATA_RESIDENT_PIN=0` (pageable resident experts so Windows pinned quota never exhausts after ComfyUI), `--ram-keep-gib 8`, `--conversation-cache-mib 0`, `--adapt-async 1`, `--spec 3`, `lazy_load: true`, `idle_unload_s: 60`, `LOCALAPPDATA` pinned on `E:`, native `before_load` hook `before_strata_load.py` calling ComfyUI `POST /free` + settling VRAM/Commit). |
| **ComfyUI `0.50.0`** | `127.0.0.1:8188` | Qwen-Image 2.1 Turbo (int8) via `extra_model_paths.yaml` + custom node `comfyui_unload_strata` (auto-calls Strata `POST /v1/unload` before every `/prompt`), all caches on `E:`. |

### Verified 128K Context Boundary & Multimodal Benchmark (Strata `--max-context 131072 --kv k8v4 --kv-grow`, Vision CPU ON)
- **Latest Official 128K Benchmark (auto KV-spill `--kv-resident 16384` with `91–99%` VRAM KV hit rate, `3,455` GPU cached experts / `5.48 GiB` VRAM, `1.00 GiB` KV RAM + `12.11 GiB` page-locked experts RAM when host idle; 64K baseline preserved on branch `ctx-64k`):**
  - **Min context warm (`43` prompt tok, `160` out):** **`147.1 tok/s` decode** (`1.32s` wall), `8.21 GiB` RAM free (`74%`), GPU `10.74/11.94 GiB`, `62°C`.
  - **Mid 60K + 2-Needle Recall (`59,205` prompt tok, `91` out):** **`4,559 tok/s` prefill** (`12.99s` TTFT), **`123.8 tok/s` decode** (`13.71s` total), **100% exact recall** (`ORBIT-64K-BERA`, `791.5 MHz`), `8.07 GiB` RAM free (`74%`), GPU `10.74/11.94 GiB`, `64°C`.
  - **Near-max 128K + 2-Needle Recall (`118,349` prompt tok, `93` out):** **`4,347 tok/s` prefill** (`27.23s` TTFT), **`125.5 tok/s` decode** (`27.96s` total), **100% exact recall** of both top & middle hidden facts (`GALAXY-128K-BERA`, `932.8 MHz`), `7.91 GiB` RAM free (`75%`), GPU `10.74/11.94 GiB`, `65°C`.
  - **Overflow (`138,558` prompt tok > `131,072`):** clean `400 invalid_request_error` (`0.08s`), post-overflow `/v1/models` `200 OK`, clean `/v1/unload` back to `24.71 GiB` RAM free / `0.79 GiB` VRAM.
- **Full-Stack Stress Test (`ComfyUI 8-step Image Gen` → Immediate `Strata 128K` Handoff, `STRATA_RESIDENT_PIN=0` + `HeadroomGiB=8` + `before_strata_load.py`, all 4 services live):**
  - **2 consecutive cycles (`ComfyUI Gen` → `Strata 128K` → `ComfyUI Gen` → `Strata 128K`):** **2/2 PASS** even when `requested 8.03 GiB > available commit 5.76 GiB` — `8.03 GiB` pageable resident experts loaded in `4s` (`pinned 0.00 GiB`), `3,357` GPU slots, `--adapt-async 1` active, **`78.6–90.2 tok/s`** decode (`7.2 GiB` RAM free, `53–55°C`), zero `[pinned-memory-exhausted]` errors.
  - **Full-Stack 128K long-context speeds right after ComfyUI:** **60K** `3,559 tok/s` prefill / `75.6 tok/s` decode (`100%` needle recall), **118K** `4,056 tok/s` prefill / `66.5 tok/s` decode (`100%` needle recall, `57°C`). Optional: run `scripts/setup_pagefile_e.ps1` once (Admin + reboot) to expand Windows Commit Limit from `~38 GiB` to `~64–72 GiB`.
- **Krita 6.0.5 Portable + `krita-ai-diffusion v2.0.1` Canvas E2E & Benchmark (0 duplicate GB, strictly on `E:`):**
  - **Custom Nodes & Detection:** `13/13` required nodes loaded (`comfyui-tooling-nodes`, `comfyui-inpaint-nodes`, `ComfyUI_IPAdapter_plus`, `comfyui_controlnet_aux`); `/api/etn/model_info` auto-detects `qwen_image_2.1_turbo_int8_convrot.safetensors` as `qwen-image21` (`Arch.qwen2`, native alpha + edit + instruction control, pre-selected built-in `Qwen 2.1 Turbo` 8-step style).
  - **Footprint & Zero `C:` Leakage:** `658 MB` Krita Portable + `147.7 MB` helper models (`2x/4x RealPLKSR` + `MAT_Places512`) on `E:`, NTFS junctions redirecting `%APPDATA%\krita` & `%LOCALAPPDATA%\krita` → `E:\Local-AI\data\krita\`.
  - **Measured Speeds & 2-Way GPU Handoff:** Strata 128K loaded → Krita Qwen 2.1 Create `1024×1024` (8 steps, auto-unloaded Strata) **`15.53s`** (`59°C`); Krita `MAT_Places512` Inpaint + `2×` AI Upscale (`2048×2048`) **`4.33s`** with **`0.00` pixel diff** outside mask (`50°C`); immediate resume back to Strata 128K **`16.84s`** (`7.29 GiB` RAM free, `47°C`, 0 errors).
- **Multimodal & Office E2E Verified (`5/5` PASS via live Open WebUI APIs):**
  1. **Excel (`.xlsx` multi-sheet):** uploaded via `/api/v1/files/` → extracted & summed accurately (`$61,400`, `BERA-2026`).
  2. **Word (`.docx` headings + table):** uploaded via `/api/v1/files/` → extracted table values accurately (`LOTUS-99`, `192.168.1.192:8443`).
  3. **Image Read (Strata Vision):** accurately identified blue circle on white background.
  4. **Image Edit (`/api/v1/images/edit`):** `ow_hooks` auto-unloaded Strata → ComfyUI `qwen_image_2_1_edit_openwebui.json` transformed blue circle into yellow smiling sun with black sunglasses in **`18.3s`** → Vision independently verified the edited image.
  5. **Word, Excel & PowerPoint (`office_files` tool, auto-enabled globally):** verified creating `.xlsx` with `=SUM(...)` formula, editing attached `.xlsx` cells/rows, creating & editing `.docx`, and creating `.pptx` slide decks (`2` slides) with clickable `/api/v1/files/<id>/content` download links.
  6. **Vietnamese Voice (STT + TTS), Hybrid RAG, Web/YouTube & vi-VN UI Verified (0 VRAM):**
     - **Vietnamese TTS:** `edge://local` hook (`vi-VN-HoaiMyNeural`, `vi-VN-NamMinhNeural`, `en-US-AriaNeural`, `en-US-GuyNeural`) with 4s timeout + `gTTS` fallback synthesized Vietnamese MP3 in `4.52s` (cached instant after).
     - **Vietnamese STT:** `faster-whisper small` (`int8`, `DEVICE_TYPE=cpu`, `WHISPER_MULTILINGUAL=true`, `WHISPER_VAD_FILTER=true`, stored on `E:\Local-AI\data\open-webui\cache\whisper\models`) transcribed Vietnamese MP3 in `4.16s` with `0.994` language confidence.
     - **Hybrid RAG & Web:** `rag.enable_hybrid_search=true` (`bm25_weight=0.5`), `web.search.result_count=5`, `yt-dlp` installed on `E:`.
     - **UI & Auth:** `DEFAULT_LOCALE=vi-VN`, 4 Vietnamese prompt suggestions active, `enable_signup=false` preserved.
  7. **System Limits & 2-Layer Auto-Compact Verified:**
     - **Max file attach:** `100 MB` per file (`rag.file.max_size = 100`), `10` files per turn (`rag.file.max_count = 10`); `~55,000`-token (`316 KB`) attached document indexed & queried via ChromaDB RAG cleanly (>32K context window).
     - **Max image input:** `8K Ultra-HD` (`7680×4320`, `33.2 MP`) read accurately by Strata Vision in `6.96s` (`max_tokens: 512` vision budget); ComfyUI Image Edit auto-resizes up to `4096×4096` around `1024×1024` aspect-preserving latents; Strata HTTP body limit `256 MiB`.
     - **Max single-turn raw text:** verified `30,833 / 32,768` tokens (`5.85s`, `5,515.8 tok/s` prefill); single raw paste `>32,768` tokens returns clean `400` (attach large texts as files instead).
     - **2-Layer Auto-Compact:** Layer 1 Native LLM Auto-Compact (`~23K` tokens > `16K` threshold) summarized older turns & preserved early facts (`PHOENIX-77`); Layer 2 `32K Context Guard` filter prevented `400` overflow even on extreme `~38K`-token multi-turn spikes (`14.34s`, preserved `PHOENIX-77`).
  8. **Admin-Only PC System Control (`🛡️ Qwen4 — Admin Control`, Package 1) Verified (`5/5` PASS):**
     - Dedicated admin-only model preset (`qwen4-admin-control`, `access_grants=[]`, `web_search=false`, `toolIds=['pc_system_control']`, `tool_approval_mode='ask'`).
     - 3-layer security isolation verified: `0` non-admin DB grants, Filter strips `pc_system_control` from non-admins and regular `qwen4-35b-a3b-ud-iq4_xs` chats, every tool function enforces `__user__['role'] == 'admin'`.
     - Verified live PC telemetry (CPU/RAM/RTX 5070 VRAM+temp/Drive E/services), `30s` minimum countdown clamp + cancelable markers for `shutdown`/`restart`/`sleep` (true Suspend via WinForms), and live Open WebUI Tool Approval Gate (`schedule_pc_power` pauses in `status=pending` waiting for Admin Approve/Reject click).
- **Admin account note:** Admin email in `data/open-webui/webui.db` (`user` + `auth` tables) updated to `binhducnguyen2010@gmail.com`.

## 4. First-Time Setup Checklist in Open WebUI (`http://127.0.0.1:3000`)
1. Open `http://127.0.0.1:3000` (or `https://192.168.1.192:8443` on phone) and create the first Admin account.
2. Verify Chat: select **`qwen4-35b-a3b-ud-iq4_xs`** (pre-configured via `OPENAI_API_BASE_URL=http://127.0.0.1:8190/v1`).
3. Configure ComfyUI workflow (one time):
   - Go to **Admin Panel → Settings → Images** (`ComfyUI`, `http://127.0.0.1:8188` is pre-filled).
   - Upload [`workflows/qwen_image_2_1_openwebui.json`](workflows/qwen_image_2_1_openwebui.json).
   - Map nodes: `prompt` → node `5` (`prompt`), `seed` → node `6` (`seed`), `steps` → node `6` (`steps`), `model` → node `1` (`unet_name`).
4. Automatic 12 GB VRAM handoff (2-way, zero manual switching): Strata runs ComfyUI `POST /free` via `before_load` before loading Qwen4 (`idle_unload_s: 60`), while [`scripts/ow_hooks/sitecustomize.py`](scripts/ow_hooks/sitecustomize.py) + [`scripts/comfyui_unload_strata_hook.py`](scripts/comfyui_unload_strata_hook.py) auto-unload Strata before ComfyUI image generation/editing.

## 5. On-Demand Management & Weekly Updates (0 RAM / 0 VRAM when OFF)
- **System Tray Icon:** Open **Start Menu → Local AI → Local AI Tray Manager** (or `E:\Local-AI\Shortcuts\Local AI Tray Manager.lnk`) — right-click for **Bật Full**, **Bật Chỉ Chat (Nhẹ RAM)**, **Tắt sạch**, **Giải phóng VRAM ngay**, **Tự động tắt sau 2 giờ rảnh** (checkbox toggle, **default OFF**, saved in `data\run\manager_settings.json`), and **Kiểm tra cập nhật ngay**.
- **Weekly Update Checker & Auto-Backup:** Windows Task Scheduler **`LocalAI-WeeklyUpdateCheck`** runs every **Sunday 10:00 AM** (`StartWhenAvailable=True`, 0 background RAM), hot-backs up `webui.db` (via `sqlite3.backup`), `.webui_secret_key`, `certs/`, and `manager_settings.json` to `E:\Local-AI\data\backups\` (retains last 4 snapshots), checks Open WebUI (PyPI + GitHub Release Notes), Strata (GitHub), ComfyUI (GitHub), and official `Qwen`/`Comfy-Org`/`unsloth` Hugging Face repos, writes both Markdown + dark-mode browser HTML (`E:\Local-AI\data\reports\update_report_latest.html`), displays an orange badge + top menu banner in **Tray Icon** whenever updates exist, and notifies only when updates exist (never auto-overwrites).
- **Pre-Release Review Verified:** Fixed `check_updates.py` to query official `Qwen` & `Comfy-Org` HF authors directly, upgraded `tray_manager.py` 2h idle detection to read `MAX(updated_at)` from SQLite `chat` table (immune to background WAL/tab polling), guarded `Mở trên PC` when services are stopped, and extended Windows 11 toast visibility (`4s`). Confirmed 0 `C:` leakage (`AppData\Local\Strata`, `AppData\Roaming\Caddy`, `.cache\huggingface`, `.cache\whisper` all absent).
```powershell
# Launch Full (hidden, waits for /health, opens browser) or Chat-Only
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\start_all.ps1 -OpenBrowser -Notify
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\start_all.ps1 -ChatOnly -OpenBrowser -Notify

# Gracefully unload VRAM/RAM and stop all services (0 RAM / 0 VRAM)
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\stop_all.ps1 -Notify

# Launch System Tray Manager / Run update check manually
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\start_tray.ps1
powershell -ExecutionPolicy Bypass -File E:\Local-AI\scripts\check_updates.ps1 -NotifyAlways -OpenReport
```
