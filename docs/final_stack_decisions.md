# Final Stack Decisions (authoritative addendum)

**Date:** 2026-12-24 · **Status:** Locked by user · **Scope:** plan/spec only (no application code yet)

> This document **supersedes** any conflicting text in `implementation_spec.md`, `comfyui_and_lan_runbook.md`, and `original_plan.md`. Where those files mention `cu128`, a `uv` + `git clone` ComfyUI install, SDXL/Flux as the primary image model, a separate Qwen-Image-Edit, or Phase 2 as a separate edit model, follow this file instead. All other contracts (paths, ports, auth, CSRF, SQLite, state machine, cleanup) remain as in the spec.

## 1. Locked choices

| Area | Decision |
|---|---|
| Chat | **Qwen4-35B-A3B** (open-weight MoE, ~35B total / ~3B active, Apache-2.0 per search results) |
| Image generate + edit | **ComfyUI + Qwen-Image 2.1** (one checkpoint covers text-to-image and instruction edit) |
| Default image variant | **Qwen-Image 2.1 Turbo, int8** (8 steps); base int8 (25 steps) as optional higher-quality mode |
| Fallback / optional | SDXL (light fallback), Flux.1 Schnell — optional only, not required for MVP |
| Removed from plan | Qwen 4B chat fallback, separate Qwen-Image-Edit, `cu128` wheels, `uv`-based ComfyUI install |

## 2. ComfyUI (verified on this host, read-only check)

- Location: `E:\Local-AI\runtimes\comfyui\ComfyUI_windows_portable` (Windows Portable NVIDIA build, already extracted).
- Verified: ComfyUI **0.50.0**, embedded Python **3.13.14**, PyTorch **2.14.1+cu130**, CUDA available = True, arch list includes **`sm_120`** (Blackwell/RTX 5070). This satisfies the upstream requirement of `cu130` or higher.
- **Do not run `run_nvidia_gpu.bat` as-is** for Studio; it may bind differently. Use the hardened launcher below.
- Launch (loopback only; never bare `--listen`, never wildcard CORS):
  `python_embeded\python.exe -s ComfyUI\main.py --windows-standalone-build --listen 127.0.0.1 --port 8188 --disable-auto-launch`
- Model files live under `E:\Local-AI\models\` and are exposed through `ComfyUI\extra_model_paths.yaml` (folders: `diffusion_models`, `text_encoders`, `vae`).
- Pin ComfyUI to 0.50.0 (no auto-update). Update only deliberately; re-run the smoke test afterwards.
- Verified native Qwen-Image 2.1 nodes present in `ComfyUI\comfy_extras\nodes_qwen.py`: **`TextEncodeQwenImage21`** ("Text Encode Qwen Image 2.1") and **`QwenImage21Cache`**. No nightly upgrade or custom nodes are required for Phase 1/2.

## 3. Qwen-Image 2.1 model artifacts (from ComfyUI docs)

| Role (`model_artifacts.artifact_role`) | File | Notes |
|---|---|---|
| `unet` | `qwen_image_2.1_turbo_int8_convrot.safetensors` | default (8 steps) |
| `unet` | `qwen_image_2.1_int8_convrot.safetensors` | optional base (25 steps) |
| `clip` | `qwen3vl_8b_int8_convrot.safetensors` | text encoder, lower memory |
| `vae` | `qwen_image_2.1_vae_bf16.safetensors` | shared |

- Prompt-enhancer encoders (`qwen3.5_9b_..._pe_t2i/_pe_i2i`) are **disabled** (save RAM/VRAM).
- `models_manifest.json` records `task_type` `txt2img` and `img2img` for the same model; both use the same artifacts. Record SHA-256, size, source URL, and license for every file.
- File sizes and the 2.1 license are **not yet verified**; record them from the Hugging Face repo `Comfy-Org/Qwen-Image-2.1` at download time. `min_free_vram_mib` must stay `<= 9500`; set the final value after the first benchmark.
- Native output up to 2048x2048, alpha channel supported. MVP presets: start at 1024x1024 and add larger presets only after measuring VRAM/time.
- Reported by users on RTX 5070 12 GB: roughly 9–34 s per image (unverified; settings unknown). Plan to measure on this host.

## 4. Chat: Qwen4-35B-A3B

- Architecture (per community/public summaries, released 2026-12-03, Apache 2.0): MoE ~35B total / ~3B active (256 routed + 1 shared expert), + ~20B N-gram/PLE table (offloadable to RAM or NVMe) + ~2B MTP module, multimodal, up to 1M context. File sizes: BF16 ~114 GB, FP8 ~60.2 GB, Q4_K_M ~35 GB (~24–26 GB core-only).
- Community benchmarks on **RTX 5070 12 GB** (unverified on this host):
  - **32 GB DDR5-6000 + R5 7600X**, **`UD-IQ4_XS`** (Strata, INT8 KV, MTP), 128K ctx: **~101.7 tok/s sustained** (median 114.1, peak 182), prefill ~3,150 tok/s, MTP accept 92.1% (76.1% at 96–128K). Default un-tuned expert cache was only ~21–30 tok/s.
  - **16 GB RAM + i5 Gen 10**, `UD-IQ2_XS` (PolyStrata v0.1.66), 95K ctx: ~80.1 tok/s avg, 10.8/12 GB VRAM.
  - **16 GB DDR4 + R5 5500**, `Compact v2` (Strata Q4 Lite, text-only), 8K/24K ctx: ~80.6 / 56.5–57.8 tok/s, TTFT 0.33 s, ~9.78 GiB VRAM + ~9.64 GiB RAM.
- **Target choice for `BERA` (RTX 5070, 32 GB DDR5-4800, ~16.2 GiB RAM free, ~10.0 GiB VRAM free):**
  - Start with **Strata + `UD-IQ4_XS`** (INT8 KV cache, MTP on, PLE table on RAM/NVMe, 2 GiB VRAM reserve). Avoid `IQ2_XS`/`IQ3_XXS`/`Q3`/`Compact v2` as default because users report repetition, hallucination, and overthinking on complex tasks.
  - Start at **8K–32K context** first (not 128K) since `BERA` runs a 1440p desktop + background apps leaving ~16 GiB RAM free; tune expert cache after measuring.
- **Open items before install (must be verified, not assumed):** official Strata repo/download source, license, local HTTP API (OpenAI-compatible?), `UD-IQ4_XS` GGUF source & SHA-256, Windows stability. Do not install until verified.
- Integration (Phase 1.5): a `ChatBackend` abstraction (like `InferenceBackend`), engine bound to `127.0.0.1` on its own port (not 8188/8000/8443), called only by the Studio worker/backend; browsers never reach it. Endpoints (draft): `POST /api/chat` (session-scoped), `GET /api/chat/status`. Optional "XHigh" = reasoning on (slower).
- Chat history is session-private, retention same as jobs, deletable by the user, never logged raw.

## 5. Single GPU time-sharing (chat vs image)

- Chat (~9.8 GiB VRAM) and Qwen-Image cannot be loaded together on this GPU. Enforce **one GPU workload at a time** with a single mode switch: `IMAGE` or `CHAT`.
- Switching: worker calls ComfyUI `POST /free` (unload) before loading chat; stops/unloads chat before the next image job. Expect ~30+ s per switch.
- The queue is shared. Policy: finish the current job, then switch only if the other mode has waiting work; never interrupt an active generation to start chat. Chat has an idle timeout (default 10 min) after which the engine unloads.
- Existing Gaming Mode / `vram_deferred` / disk and RAM watchdogs apply to both modes.
- Chat watchdog (from the community report, adapted): stop the chat engine if available RAM < 5 GiB or Windows commit headroom < 2 GiB; refuse to start chat if available RAM < 7.5 GiB.

## 6. Phase changes

| Phase | Before | Now |
|---|---|---|
| 1 | Image generation (SDXL) | Image generation with Qwen-Image 2.1 Turbo |
| 2 | Image edit (separate model) | Image edit with the **same** Qwen-Image 2.1 checkpoint (enable the `img2img` task; upload pipeline from spec §7) |
| 1.5 | — | Chat with Qwen4-35B-A3B (after Phase 1 works) |
| 3 | Video | Unchanged: off until benchmarked |

## 7. Minimal testing (user choice: "good enough to use")

Replace the heavy test plan with a short smoke checklist:
1. Mock backend: login, submit, queue, cancel, download, delete (backend + UI).
2. Real ComfyUI: one Qwen-Image 2.1 Turbo job end to end; confirm outputs are moved out of ComfyUI `output/` and `/history` is cleared.
3. From a phone on `https://192.168.1.192:8443`: login and one job.
4. Port check: `8188` and chat port unreachable from LAN.
5. Chat (when added): one conversation, then a switch to an image job and back.

The 20-job benchmark and extended security matrix are deferred; run them only if the service is opened to more users.

## 8. Next actions

1. Update runbook install steps to the portable build and `cu130+` (this file already overrides them).
2. Confirm Qwen-Image 2.1 template availability in ComfyUI 0.50.0; download the 3 model files and record hashes.
3. Verify Strata + Qwen4-35B-A3B sources/license/API.
4. Start implementation (scaffold, backend with mock, worker, UI), then connect real ComfyUI, then chat.
