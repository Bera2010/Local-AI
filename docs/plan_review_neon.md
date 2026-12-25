# Independent Neon Review — `plan.md` (v0.3)

- **Reviewer Role:** Neon Independent Plan Reviewer (`Gemini Neon (High)`)
- **Reviewed Artifact:** [original_plan.md](file:///e:/Local-AI/docs/original_plan.md) (`c:\Users\r4ind\Downloads\plan.md`)
- **Gate:** Pre-Implementation Plan Review Gate

---

## 1. VERDICT

**`FAIL`** *(Architectural direction is sound, but NOT implementation-ready for Phase 1 coding without a concrete engineering specification)*

`plan.md` (v0.3) is a strong high-level architecture and security policy proposal for a LAN-only AI studio. However, under the [GEMINI.md](file:///e:/Local-AI/GEMINI.md) gating rules, it **FAILS as a direct pre-implementation spec** due to **5 `[BLOCKER]`**, **6 `[MAJOR]`**, and **3 `[MINOR]`** specification gaps, security contradictions, and Windows/ComfyUI/SQLite operational traps.

**Gate Requirement:** Author `e:\Local-AI\docs\implementation_spec.md` resolving all `[BLOCKER]` and `[MAJOR]` findings combined with measured host facts from `e:\Local-AI\docs\host_audit.md`, and pass an independent Neon review gate before coding Phase 1.

---

## 2. FINDINGS

1. **`[BLOCKER]` Missing Data Schema, API Contracts, and Complete Job State Machine (`plan.md` §§5.1–5.3, 7.3, 9)**
   - State-machine contradiction: diagram lacks `RUNNING → CANCELLING → CANCELLED` and user `DELETED` vs TTL `EXPIRED`.
   - Zero SQLite DDL schemas (`sessions`, `invite_codes`, `jobs`, `job_artifacts`, `worker_heartbeats`, `system_state`, `models`, `content_reports`, `audit_events`) or REST API / transport contracts.
2. **`[BLOCKER]` ComfyUI Workflow Parameterization & Output/Input Storage Isolation Undefined (`plan.md` §§5.1, 6.1–6.2, 7.2, 7.4, 11)**
   - Must enforce structured dict node patching (never raw string replacement).
   - Must inject unique `job_<uuid>` `filename_prefix`, ingest outputs into private storage, delete ComfyUI `output/` & `input/` copies, and purge ComfyUI `/history` (`POST /history` delete) so retention/deletion and disk limits are honored.
3. **`[MAJOR]` Operational Defaults, Quotas, and Configuration Schema Left TBD (`plan.md` §§5.3, 6.1, 7.1, 7.4, 8)**
   - Must pin concrete typed defaults for prompt limits, resolution/step presets, upload bytes/pixels, timeouts, retries, per-session/global queue limits, session TTLs, retention hours, and disk watermarks.
4. **`[BLOCKER]` Contradiction Between Mandatory HTTPS/`Secure` Cookies and Plain-HTTP FastAPI MVP (`plan.md` §§5.2, 7.1, 14.3)**
   - `Secure=True` cookies are silently dropped by browsers over `http://<LAN-IP>:port`.
   - Must split strictly into `DEV_LOOPBACK_HTTP` (bound ONLY to `127.0.0.1`, `Secure=False`) and `LAN_HTTPS` (local CA TLS via Caddy or Uvicorn TLS with IP + hostname SANs, `Secure=True`), with trusted-proxy headers honored ONLY from `127.0.0.1`.
5. **`[BLOCKER]` Incomplete `Host` Allowlist, `Origin`/`Referer`, CSRF, and WebSocket/Proxy Hardening Rules (`plan.md` §§4.2, 4.5, 7.1, 11)**
   - Must define canonical `Host` validation (lowercase, port handling, reject trailing dot / duplicate `Host`), fail-closed `Origin`/`Referer` on unsafe methods, session-bound synchronizer `X-CSRF-Token`, pre-auth login CSRF bootstrap + session rotation on login.
6. **`[MAJOR]` Auth Design, Brute-Force Lockout DoS Trap, and Session Isolation Underspecified (`plan.md` §§4.4, 7.1, 11, 14.3)**
   - Global account lockout allows one LAN client to DoS the owner; must use per-IP backoff + loopback (`127.0.0.1`) admin recovery protection, `scrypt`/`Argon2id` password hashing, SHA-256 hashed session tokens in DB, step-up re-auth for destructive admin actions, and `404` on cross-session UUID job access.
7. **`[MAJOR]` Upload & Media Pipeline Missing Critical Parser/Memory Defenses (`plan.md` §7.2)**
   - Must enforce chunked streaming byte cap (`413` before full RAM buffer), magic-byte check, `Image.MAX_IMAGE_PIXELS` + pre-load header check, `is_animated` / multi-frame rejection, `ImageOps.exif_transpose()`, clean re-encode stripping EXIF/XMP/IPTC/ICC, and `nosniff` + `Cache-Control: private, no-store` download headers.
8. **`[MINOR]` Local Prompt Safety Enforcement Mechanism Undefined (`plan.md` §7.3)**
   - Must use local-only deterministic keyword/pattern filter + neutral refusal without logging raw prompts + `POST /api/jobs/{id}/report` quarantine flow.
9. **`[BLOCKER]` ComfyUI `/interrupt` Race Condition & Direct-API Cancellation Hazard (`plan.md` §5.3)**
   - API must NEVER call ComfyUI `/interrupt` directly; worker must verify `comfy_prompt_id` matches active `queue_running` before calling `/interrupt` and wait for ComfyUI idle cooldown before marking `CANCELLED`.
10. **`[BLOCKER]` SQLite Concurrency (`BEGIN IMMEDIATE`, WAL) & Restart Reconciliation Duplicate-Execution Trap (`plan.md` §§5.2–5.3, 8, 11)**
    - Must enforce `WAL`, `busy_timeout=5000`, `foreign_keys=ON`, `BEGIN IMMEDIATE` claims, persist `comfy_prompt_id` immediately upon submission, and reconcile against ComfyUI `/queue` + `/history/{prompt_id}` on startup without duplicate inference.
11. **`[MAJOR]` ComfyUI Unavailability, Cold Install, Checksum Verification, and Mockable Testability Unaddressed (`plan.md` §§5.2, 6.2, 11, 13)**
    - Must provide `InferenceBackend` interface (`ComfyUIBackend` with WS->HTTP polling fallback + `MockInferenceBackend` for deterministic tests/dev when ComfyUI/checkpoints aren't running), plus SHA-256 manifest verification and fail-closed admin health status.
12. **`[MAJOR]` Windows Operational Safeguards Lack Concrete Runtime Mechanics (`plan.md` §§3, 5.3, 8, 9)**
    - Dedicated persistent worker OS thread for `SetThreadExecutionState`, Admin Gaming Mode toggle + NVML free-VRAM headroom guard (`pynvml` + `CREATE_NO_WINDOW` `nvidia-smi` fallback), multi-volume `shutil.disk_usage()` watermarks with hysteresis, and separation of elevated one-time firewall/CA setup from unprivileged runtime.
13. **`[MINOR]` RTX 5070 (Blackwell / `sm_120`) Windows Runtime Compatibility Risk (`plan.md` §§3, 5.2, 6.1)**
    - Pin PyTorch 2.7+ / CUDA 12.8+ baseline for Blackwell `sm_120` when installing ComfyUI.
14. **`[MINOR]` SQLite Backup Safety, Windows File-Lock Retention Edge Cases, and Redacted Rotating Logs (`plan.md` §§7.4, 8, 9)**
    - Use SQLite `backup()` API, file-lock-tolerant unlink retry reaper on Windows, and redacted `RotatingFileHandler` logs.
