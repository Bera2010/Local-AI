# Free AI Studio — Technical Plan

**Version:** 0.3 — adversarial second-pass revision  
**Date:** 2026-12-24  
**Status:** Revised architecture proposal — LAN-only MVP  
**Primary goal:** Build a local-network AI studio that can generate images, edit images, and later generate short videos using the owner's home PC. Only devices connected to the designated home Wi-Fi/LAN can access it.

---

## 1. Executive decision

Change the original proposal from a public Internet-facing website to a **LAN-only web application**. The AI host PC and client devices may all use Wi-Fi; wired Ethernet is optional, not a requirement.

- The AI host PC joins the trusted home Wi-Fi and receives a stable reserved LAN IP. Phones/laptops join the same trusted LAN (they do not have to use the same Wi-Fi band, provided the router bridges those bands and does not isolate clients).
- Users open the app using the host's reserved Wi-Fi IP and port, or a local name such as `ai-studio.home.arpa` if the router/local DNS supports it.
- AI inference, uploads, and downloads stay inside the home network. Do not route user images through external AI APIs or public storage. Disable or audit telemetry and outbound calls by application components/custom nodes; “local inference” alone does not prove that every process has zero Internet traffic.
- Do not expose the app to the public Internet. No Cloudflare Tunnel, public DNS record, router port forwarding, DMZ, or UPnP mapping is required.
- A wired Ethernet connection may improve stability/throughput for large output transfers, but do not make it a deployment prerequisite. Wi-Fi coverage, router/AP bridging, client isolation, and signal quality must be tested in the actual rooms.
- The GPU remains the main generation bottleneck. LAN bandwidth affects upload/download and responsiveness, but it does **not** make model inference itself faster.

This scope is safer, cheaper, and easier to operate than a public service. It is suitable for a household, a small trusted group, or a private demo network. It is **not** an Internet-public community service: people outside the Wi-Fi/LAN cannot access it unless a separately designed VPN/remote-access phase is approved later.

## 2. Goals and non-goals

### Goals

1. A responsive web UI usable from phones, tablets, and computers on the same local network.
2. Three product areas, released in phases:
   - Image generation.
   - Image editing (upload an image and apply a controlled edit workflow).
   - Short image-to-video / text-to-video experiments only after hardware benchmarks pass.
3. One controlled GPU job queue; clear waiting/running/completed/failed states.
4. Local-first privacy: uploads and outputs stored on the AI PC, with short retention and explicit deletion.
5. Admin controls for model enablement, quotas, queue pause, disk usage, and emergency shutdown.
6. Safe recovery after app restart, PC restart, or a failed model job.

### Non-goals for the MVP

- Access from the public Internet.
- Multiple concurrent GPU inference jobs.
- Long/high-resolution video generation or real-time video.
- User-supplied ComfyUI workflows, custom nodes, Python code, or model uploads.
- Public user registration, payments, social gallery, or permanent cloud accounts.
- Guaranteed uptime. The service is available only while the PC and home router are powered on.

## 3. Hardware baseline and constraints

Current known PC baseline:

| Component | Known configuration | Design implication |
|---|---|---|
| CPU | Intel Core i5-13400F | Adequate starting point for a single-user/small-group app; benchmark media preprocessing and concurrent uploads. |
| RAM | 32 GB DDR5 | Useful for model offload and application services, but not a substitute for VRAM. |
| GPU | NVIDIA RTX 5070, 12 GB GDDR7 | The key constraint. Select quantized/light workflows and benchmark each model/resolution. Do not assume full-precision large image/video models fit. |
| Storage | 500 GB NVMe + 500 GB NVMe | Total capacity is tight once OS, model weights, caches, and generated media accumulate. Reserve a dedicated model/output location and enforce retention. |
| Network | AI host PC and clients use home Wi-Fi; router/AP model and Wi-Fi adapter capability unknown | Ethernet is optional. Validate host Wi-Fi adapter, signal, DHCP reservation, same-LAN reachability, AP/client isolation, and real transfer speed before deployment. |

NVIDIA lists the RTX 5070 with 12 GB GDDR7. That VRAM capacity is why model choice must be benchmark-driven rather than based only on a model's advertised capability. [NVIDIA RTX 5070 specifications](https://www.nvidia.com/vi-vn/geforce/graphics-cards/50-series/rtx-5070-family/)

**Storage recommendation:** Do not assume the full nominal 1 TB is available: the OS, games, applications, checkpoints, caches, and outputs share that capacity. Measure actual free space on each SSD and keep model/output folders separate. Do not buy more hardware before measuring the MVP. If several image models, video checkpoints, and outputs are retained, consider a separate 2 TB NVMe data/model drive. Keep at least 15–20% of the data volume free; stop accepting new jobs at a configured low-space watermark.

## 4. LAN-only network design

### 4.1 Intended topology

```text
Phone / Laptop / Tablet
(on trusted Wi-Fi SSID; wired client also okay)
             )) Wi-Fi / private LAN ((
       Home Wi-Fi Router / AP
             )) Wi-Fi / private LAN ((
       AI Host PC (Wi-Fi; reserved LAN IP)
       ├── Local Web UI + API
       ├── Job Queue / Scheduler
       ├── AI Worker
       ├── ComfyUI API (loopback only)
       ├── Model files on local NVMe
       └── Temporary input/output storage
```

### 4.2 Access method

1. Assign the AI PC's **Wi-Fi adapter** a DHCP reservation so its LAN IP does not change. If the OS/router uses per-network randomized Wi-Fi MAC addresses, confirm that the reservation is tied to the stable address used on this SSID; otherwise use a stable per-SSID MAC or a carefully chosen static address outside the DHCP pool.
2. Use a local name such as `ai-studio.home.arpa` only if the router/local DNS supports it. `home.arpa` is the reserved naming domain for residential home networks (RFC 8375). If local DNS is unavailable, use the reserved Wi-Fi IP and port.
3. Bind the web app listener to the reserved Wi-Fi IP where practical. Binding to `0.0.0.0` is acceptable only with a verified host-firewall rule and a test that no other interface exposes it. On Windows, mark the home network **Private** only when it is trusted; never open the app port on the Public profile.
4. Bind ComfyUI to loopback (`127.0.0.1`) and let only the backend/worker call it. Current ComfyUI CLI source shows that `127.0.0.1` is the default, while `--listen` with no IP listens on all IPv4/IPv6 addresses. Therefore omit `--listen` or explicitly set `--listen 127.0.0.1`; never use the bare `--listen` flag for this design. Do not enable permissive CORS such as `--enable-cors-header *`.
5. Configure the host firewall to allow the app port only from the intended local subnet/VLAN. Remember: a subnet allow rule cannot distinguish family members from guests when both share that same subnet; use app authentication or network segmentation as well. Deny other inbound ports by default.
6. Do not configure router port forwarding, DMZ, public DNS, or UPnP. Disable UPnP if it is not needed for other household devices.

### 4.3 Wi-Fi settings and expected performance

- **Host connection:** PC Wi-Fi is supported and is the intended deployment here. Ethernet is an optional later upgrade if Wi-Fi stability or large-file transfer speed becomes a problem; it is not required for the app to work.
- **Client connection:** Prefer a clean 5 GHz or 6 GHz connection if supported. 2.4 GHz can still work for control/API traffic, but large image/video downloads may be slower or less stable. Devices do **not** need to be on the same radio band; they need to be on a network where the router bridges their traffic to the host and client/AP isolation is off.
- Keep the AI host and clients on the same trusted LAN, or add an explicit firewall rule between a dedicated AI Wi-Fi VLAN and the AI host. A guest SSID commonly blocks peer-to-peer/LAN access; with client/AP isolation enabled, clients may not reach the server even though they are connected to Wi-Fi.
- Mesh Wi-Fi repeaters and wireless backhaul may lower throughput. Test from the exact room where the client will be used.
- The home Internet/WAN speed is not the limiting factor for local upload/download once all devices are on the same LAN. Router/AP capacity, Wi-Fi signal and contention, client isolation/routing, and disk throughput still matter. Record an actual upload/download test; do not infer speed from the ISP plan.

### 4.4 Important access-control decision

“Anyone who joins the Wi-Fi can open the app” means the Wi-Fi password becomes the outer gate. That is acceptable only for a trusted household network. If visitors or tenants can join the same Wi-Fi, add a separate app PIN/session gate and preferably a dedicated SSID/VLAN.

Recommended safer layout:

- Create a dedicated SSID, e.g. `AI-Studio`, with WPA2-AES or WPA3 and a separate password, if the router supports it. Put the AI PC on that same SSID/VLAN or create a narrow ACL allowing clients to reach only the app port on the AI PC.
- **Require an app access gate even on LAN** when any guest/tenant/visitor may know the Wi-Fi password. Use a separate app passcode or individual invite codes, short-lived sessions, and rate limiting. Wi-Fi membership alone is not user authentication.
- Do not give Wi-Fi clients access to Windows file sharing, RDP, SSH, router administration, or other home devices.
- If the router cannot create VLAN/ACL rules, keep the app on the trusted home SSID and make the app passcode mandatory. Do not use an open/public or guest Wi-Fi network with client isolation enabled.

### 4.5 LAN security caveat

LAN-only does not automatically mean secure. A compromised phone/laptop, a guest with the Wi-Fi password, or a malicious user on the same subnet may still send requests to the app. In addition to network controls, defend against browser-origin attacks: validate the `Host` header against an allowlist (to reduce DNS-rebinding/host-header abuse), validate `Origin`/`Referer` on state-changing requests, use CSRF tokens for cookie-authenticated sessions, and never use GET requests to mutate state. CORS is not a substitute for CSRF protection. Keep rate limits, upload validation, queue limits, and host firewall rules even when the app is not Internet-facing.

## 5. Application architecture

### 5.1 Recommended logical components

| Component | MVP responsibility | Notes |
|---|---|---|
| Frontend | Image / edit / video screens, upload, prompt controls, queue status, gallery | Serve all assets locally; avoid external fonts/analytics that leak client metadata. |
| Backend API | Sessions, validation, quotas, job creation, status, deletion, admin actions | The only network-facing application service. |
| Job store/queue | Durable job records and one-at-a-time GPU scheduling | Keep queued/running status consistent through restart. |
| Worker | Claims one job, prepares fixed workflow, submits to ComfyUI, tracks completion | One GPU worker initially. |
| ComfyUI | Executes approved image/edit/video workflows | Local-only; never expose its admin/API port to Wi-Fi clients. |
| Storage manager | Temporary input, output, thumbnails, retention cleanup | Store outside web root; serve downloads through authorized backend endpoints. |
| Admin page | Pause queue, cancel jobs, select enabled models, inspect disk/VRAM/errors | Protect with a separate admin credential. |

### 5.2 Suggested implementation stack

Use a simple, modular stack rather than deploying many microservices:

- **Frontend:** React + Vite (or equivalent static SPA) served by the backend/reverse proxy on the LAN.
- **API:** Python FastAPI.
- **Queue and job metadata:** Use SQLite on a local SSD for the single-PC MVP, with transactional job claims, a worker lease/heartbeat, a stale-job reaper, and startup reconciliation. Do not put the database on a network share. Add Redis/RQ or PostgreSQL only if measured contention or operational needs justify the added service.
- **Inference engine:** ComfyUI, called through its HTTP/WebSocket API by the backend worker.
- **Serving/TLS:** For the MVP, FastAPI can serve the built frontend and API from one same-origin host/port, reducing proxy and CORS complexity. Add Caddy/Nginx only when needed for local HTTPS or routing. Before accepting reusable passwords/session cookies from multiple devices, configure HTTPS with a locally trusted certificate/CA; do not train users to ignore browser certificate warnings.
- **Deployment:** Pin Python/package/model versions. Use a reproducible environment and startup scripts. Docker is optional, not a requirement; verify NVIDIA GPU access before choosing containers. Run the app/worker under a non-administrator OS account with access only to required data/model directories.

ComfyUI's server exposes prompt submission and queue/status routes. The backend should wrap these routes rather than allowing browsers to call ComfyUI directly. [ComfyUI server routes](https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/comms_routes.mdx)

### 5.3 Job lifecycle

```text
SUBMITTED
   |
   v
VALIDATING -- rejected --> FAILED_VALIDATION
   |
   v
QUEUED ---- cancelled --> CANCELLED
   |
   v
RUNNING --- timeout/crash --> FAILED
   |
   v
SUCCEEDED
   |
   v
EXPIRED (after retention period)
```

Required behavior:

- One active GPU job initially; no parallel inference until benchmark evidence shows safe headroom. The app may accept multiple queued jobs, but it must clearly state that only one inference job runs at a time.
- Show queue position and a measured/estimated wait range only after collecting timing data.
- Users can cancel queued jobs. A running job may be marked for cancellation, but the worker must safely stop or finish/clean up the process.
- Enforce authenticated per-user/per-session active-job, queue-depth, upload-size, and daily limits on the server. Choose conservative launch values before pilot and tune them using measurements; do not rely on disabled buttons or client-side validation.
- Add a job timeout, stale-job reaper, worker heartbeat, bounded retry policy, and startup reconciliation.
- Do not retry an expensive failed job indefinitely.
- Define safe cancellation semantics using ComfyUI queue/interrupt operations; do not blindly kill the whole ComfyUI process for an individual user cancellation.
- Pause queue automatically if VRAM, RAM, disk space, temperature, or worker health crosses safety thresholds.

## 6. Model strategy

### 6.1 Release order

**Phase 1 — image generation**

- Select one image model/workflow that can reliably run within 12 GB VRAM using a documented quantization/offload setup.
- Start with a limited set of resolutions, one output per job, and conservative step counts.
- Measure warm-start and cold-start time, peak VRAM, system RAM, disk usage, and failure rate.

**Phase 2 — image editing**

- Add one image-edit model/workflow only after measuring its peak memory and validating image fidelity.
- Limit input dimensions and output count; upscale only as a separate queued task.
- Ensure the workflow does not accept arbitrary paths, custom node definitions, scripts, or user-supplied workflow JSON.

**Phase 3 — short video experiments**

- Keep video disabled by default.
- Enable only one small/quantized workflow after a repeatable benchmark on the actual PC passes the acceptance criteria in Section 11.
- Restrict clip duration, frame count, resolution, and number of jobs per session.
- If the model cannot complete reliably within memory, thermal, and time limits, do not release video on this PC. Keep it as a private experiment or move video inference to a separate GPU later.

### 6.2 Model approval checklist

Before adding any checkpoint/workflow, record:

- Model name, exact version/revision, source URL, SHA-256 checksum, and download date.
- Separate licenses for code, weights, LoRAs, VAEs, and any custom nodes.
- Commercial-use, redistribution, attribution, user-output, and acceptable-use restrictions.
- Minimum VRAM/RAM and tested resolution/frame profile.
- Known security issues and custom-node dependencies. Treat custom nodes as executable third-party code, not passive plugins.
- Run the inference process under a non-admin OS account; do not permit user-supplied nodes, scripts, model files, or workflow JSON.
- Rollback path and the last known-good version.

Do not assume a model is safe for a free public service simply because its weights can be downloaded. “Free to download” and “permitted for redistribution/commercial hosting” are different questions.

## 7. Security and abuse controls

### 7.1 Network and service hardening

- No Internet-facing port, tunnel, reverse proxy, public DNS, or router port forwarding.
- ComfyUI bound to loopback only.
- Host firewall: deny inbound by default; allow only the app port from the designated LAN/VLAN.
- App requires a user access gate for shared/visitor networks; admin page requires a separate strong credential and step-up confirmation for destructive actions. Never reuse the Wi-Fi password as the admin password. Store password verifiers securely, rate-limit failed attempts, and provide a way to revoke all sessions.
- Use CSRF tokens plus strict `Origin`/`Referer` validation for state-changing browser requests; set explicit cookie attributes (`HttpOnly`, `SameSite`, and `Secure` when HTTPS is enabled), rotate/revoke sessions, and use strict same-origin CORS. CORS alone is not a CSRF defense.
- Validate allowed `Host` values and the expected local app origin to reduce DNS-rebinding/host-header abuse. Never trust a client-supplied hostname or forwarded header unless it comes from a trusted local reverse proxy.
- Keep dependencies and NVIDIA drivers updated through planned maintenance, not blind automatic production upgrades.
- Do not install unreviewed ComfyUI custom nodes. Pin versions and review their source before enabling.

### 7.2 Upload handling

- Allow only required image formats initially (for example JPEG, PNG, and WebP); video formats remain disabled until Phase 3.
- Validate extension, decoded content, MIME, and file signature; never trust the browser's `Content-Type` header alone.
- Enforce byte-size, pixel-count, frame-count, and decompression limits.
- Generate random server-side filenames; do not use user-provided paths or filenames as filesystem paths.
- Decode and re-encode supported images, strip unnecessary metadata (including EXIF/GPS), and store outside the web root.
- Never let an uploaded file become executable or a ComfyUI workflow/configuration file.
- Apply filesystem least privilege; the worker should only access required model/input/output directories. Run ComfyUI/custom-node code under a non-admin account and keep the Windows user profile, browser profile, and personal files outside its write permissions where practical.

OWASP recommends allowlisted file types, content/signature checks, generated filenames, size limits, storage outside the web root, and defense in depth. [OWASP File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)

### 7.3 Prompt and output safety

- Publish a short acceptable-use policy even for a private network.
- Block or refuse illegal content, sexual content involving minors, non-consensual intimate imagery, and attempts to create deceptive impersonation or harassment material. Do not treat a policy page alone as an enforcement control: add prompt/upload checks and a report-and-disable workflow proportionate to the small LAN pilot.
- Add a report/delete route for problematic outputs.
- Do not create a public gallery or shared-by-default links in the MVP.
- Generated outputs are private to the originating session unless the user explicitly exports/shares them.

### 7.4 Privacy and retention

- Process images locally; do not call external image/video APIs.
- Do not store prompts or inputs longer than necessary for job recovery and history.
- Default retention proposal: temporary inputs removed after job completion or within 24 hours; outputs deleted after 24–48 hours unless user explicitly saves/exports them. Make retention configurable.
- Provide “Delete my job and files” action that removes input, output, thumbnail, and associated metadata.
- Avoid telemetry/analytics that send prompts, image metadata, or device details to third parties.
- Display a local privacy notice explaining what is stored, why, for how long, and who administers the PC.
- Before operating beyond a trusted personal/household pilot, obtain a current legal review of the laws that may be relevant to this AI service and its users. As of this plan date, the official Government portal lists Law 91/2025/QH15 and Decree 356/2025/ND-CP on personal data protection (effective 2026-01-01), Law 116/2025/QH15 on cybersecurity (effective 2026-07-01), and Law 134/2025/QH15 on artificial intelligence (effective 2026-03-01). Applicability depends on actual use, users, data, and operator role; this plan does not interpret or determine legal applicability. [Law 91/2025/QH15](https://vanban.chinhphu.vn/default.aspx?docid=214590&pageid=27160) · [Decree 356/2025/ND-CP](https://vanban.chinhphu.vn/?docid=216387&pageid=27160&typegroupid=4) · [Law 116/2025/QH15](https://vanban.chinhphu.vn/?docid=216499&pageid=27160) · [Law 134/2025/QH15](https://vanban.chinhphu.vn/?classid=1&docid=216334&pageid=27160)

## 8. Storage and power operations

- Keep model files, temporary inputs, outputs, and application data in separate directories.
- Set an output retention policy and automated cleanup job.
- Do not expose raw storage directories as static public folders; authorize each download.
- Track free disk space and stop new jobs at a configured threshold.
- Keep a manifest of enabled models and their checksums.
- PC must not sleep while jobs are queued/running. Configure sleep policy carefully; keep normal power-saving options when idle. Keep Wi-Fi power management from disconnecting the host during jobs.
- Define an owner “gaming mode”: pause new GPU jobs while a 1440p game is running, or explicitly test and accept the performance/VRAM trade-off. Do not promise uninterrupted gaming and inference on the same 12 GB GPU.
- Consider a UPS for the PC/router if the service needs to survive short power interruptions. A job interrupted by power loss must be recoverable as failed, not left stuck forever.
- Back up configuration, database, and model manifest; generated media need not be backed up by default.

## 9. Admin and observability

Minimum local admin dashboard:

- GPU name, VRAM used/free, temperature, utilization.
- CPU/RAM usage, disk free space, queue length, active job, worker heartbeat.
- Per-model average generation time and failure rate.
- Pause/resume queue, cancel job, disable model, clear expired files.
- Recent errors without logging raw prompts or private image content by default.

Log job ID, timestamp, model version, durations, status, and resource metrics. Avoid logging secrets, session tokens, or full image paths that reveal private user data.

## 10. Risks and mitigations

| Risk | Severity | Mitigation / decision |
|---|---|---|
| RTX 5070 12 GB cannot run a chosen model reliably | High | Benchmark before selection; use quantized/light workflows; keep only one GPU worker. |
| Video job occupies GPU for too long | High | Video disabled until Phase 3; low frame/duration caps; queue timeout and per-session limits. |
| Anyone with Wi-Fi password can use the app | High | Dedicated SSID/VLAN, app PIN, per-session limits, admin-only controls. |
| Guest Wi-Fi isolates clients | Medium | Use trusted SSID or explicit VLAN ACL; test client-to-host connectivity. |
| App accidentally becomes Internet-exposed | High | No tunnel/port-forward/DMZ/UPnP; host firewall; periodic external reachability check. |
| Malicious or malformed upload crashes parser/worker | High | Allowlist, decode/re-encode, file/pixel limits, patch dependencies, isolate worker paths. |
| Malicious ComfyUI custom node compromises host | High | Avoid custom nodes where possible; review/pin dependencies; run with least privilege. |
| Disk fills with outputs/checkpoints | High | Retention, disk watermark, quotas, cleanup, separate data volume. |
| PC sleep, crash, or power loss leaves jobs stuck | Medium | Worker heartbeat, startup reconciliation, timeout, optional UPS. |
| Model license does not allow intended use | High | Maintain model manifest and approve licenses before deployment. |
| User expects remote/public access | Medium | Clearly label “Only available on home Wi-Fi/LAN”; remote access is a separate future project. |
| Privacy or personal-data obligations are overlooked | High | Local-first processing, transparent notice, deletion, legal review before wider access. |

## 11. Verification and acceptance criteria

Do not call the MVP complete until all applicable tests pass.

### Network tests

- The AI host PC itself is connected by Wi-Fi; a phone on the intended SSID can open the UI and submit a job. Test both same-band and cross-band clients if the router separates 2.4/5/6 GHz radios.
- A device on guest Wi-Fi or outside the LAN cannot reach the app (unless explicitly allowed by the network design).
- ComfyUI's UI/API port is unreachable from client devices.
- No public port-forwarding or tunnel exists; app is not reachable from mobile data when Wi-Fi is off.
- App remains reachable by local IP after DHCP renewal/reboot because of reservation; the reservation remains correct if Wi-Fi MAC randomization is enabled.
- Test from the exact room and mesh node where users will connect; record local upload/download throughput and reconnect behavior.

### Functional tests

- Submit, queue, cancel, complete, and download image jobs from both phone and PC.
- Queue state survives an API/worker restart without duplicate inference.
- Invalid file types, oversized files, malformed images, and too-large dimensions are rejected safely.
- An expired job removes input/output/thumbnail and database metadata according to retention policy.

### Performance tests

- Benchmark at least 20 image jobs across cold and warm starts for each proposed workflow.
- Record median and p95 generation time, peak VRAM, peak RAM, temperature, disk writes, and failure rate. Test both an idle desktop and the owner’s normal gaming workload; document whether service jobs are paused during gaming.
- Run a small multi-client test (for example, 3–5 devices) to measure UI/API responsiveness while the GPU queue is active.
- Do not claim “fast” or publish expected wait times until these tests are measured.
- Video needs its own benchmark set and explicit approval; image results cannot be extrapolated to video.

### Security tests

- Only expected LAN source ranges can reach the app port.
- ComfyUI is loopback-only.
- User-supplied workflow JSON, file paths, scripts, and arbitrary URLs are rejected.
- Session A cannot retrieve Session B's inputs/outputs by guessing IDs or by calling direct ComfyUI `/history` or `/view` routes.
- Admin actions cannot be invoked by normal sessions.
- CSRF, invalid/missing Origin, hostile Host header, and DNS-rebinding-style requests are rejected for state-changing endpoints.
- Rate limits and queue caps are enforced server-side, not only by the UI.

## 12. Roadmap

### Phase 0 — LAN and hardware validation

- Confirm host OS, router model, host Wi-Fi adapter/standard, Wi-Fi signal, LAN subnet, and whether guest/client isolation is enabled.
- Connect the AI PC and one phone to the intended trusted Wi-Fi; Ethernet is not required. Confirm that both devices can reach one another on the LAN.
- Reserve the AI PC Wi-Fi IP and verify the reservation against the Wi-Fi MAC used on that SSID.
- Confirm that no port forwarding, DMZ, tunnel, or UPnP mapping is present.

**Exit:** phone and PC can reach the test page locally; a mobile-data device cannot.

### Phase 1 — Image-generation MVP

- Build UI, API, sessions, queue, worker, one ComfyUI workflow, local storage, and admin controls.
- Run image benchmarks and tune limits.
- Add retention, upload validation, and network/firewall configuration.

**Exit:** network, functional, performance, and security tests in Section 11 pass.

### Phase 2 — Image editing

- Add one approved image-edit workflow.
- Add input dimension controls, metadata stripping, and test cases for identity/structure preservation.
- Re-run capacity and multi-client tests.

**Exit:** edit quality and memory stability are acceptable; license review is complete.

### Phase 3 — Short video pilot

- Evaluate one candidate video workflow against 12 GB VRAM.
- Set strict duration, frame count, resolution, and job caps.
- Keep the feature hidden/disabled unless it reliably meets the performance and failure criteria.

**Exit:** repeatable video benchmark succeeds without destabilizing image workflows or the host PC.

### Phase 4 — Optional remote access (not approved by this plan)

Remote access would change the threat model and create new obligations. Do not enable it by simply adding a tunnel or port forwarding. It requires a separate architecture review, VPN/authentication design, TLS, abuse controls, monitoring, and legal review.

## 13. Open decisions before implementation

These are environment facts to inspect, not reasons to delay the plan:

1. Host OS and exact ComfyUI installation method.
2. Router/AP model, PC Wi-Fi adapter model/standard, 2.4/5/6 GHz support, mesh/backhaul topology, client isolation, DHCP reservation, and VLAN/ACL support.
3. Exact local subnet and reserved Wi-Fi IP; whether the host Wi-Fi MAC is randomized per SSID.
4. Whether the network is household-only or includes visitors/tenants; until confirmed otherwise, require an app access PIN for anyone beyond the owner.
5. Which image model/workflow passes the benchmark and license review.
6. Actual free space on each SSD after accounting for OS, games, models, caches, and retention.
7. Whether AI jobs should pause whenever the PC is used for gaming.

## 14. Adversarial second-pass review and release gates

### 14.1 Reviewer independence disclosure

This revision is an adversarial desk review performed in this session using separate architecture, network-security, application-security, hardware-capacity, operations, and legal-check lenses, plus current primary-source checks. **No separate external agent or independent runtime reviewer was available**, so this must not be described as an independent agent audit or a penetration test. A separate engineer should review the implementation before any wider access.

### 14.2 Findings and disposition

| ID | Finding | Priority | Required disposition |
|---|---|---|---|
| R-01 | The prior plan required Ethernet for the AI host, conflicting with the actual Wi-Fi-only host setup. | High | Corrected: host and clients may all use Wi-Fi; Ethernet is optional. Validate bridging, isolation, signal, DHCP reservation, and throughput. |
| R-02 | Wi-Fi password/subnet membership is not user-level authentication. | Critical | App access gate required for shared or visitor networks; per-session authorization and server-side quotas required. |
| R-03 | “Strict CORS” was listed beside CSRF protection but could be misread as a substitute. | Critical | Corrected: CSRF tokens and Origin/Referer validation are separate controls; no state-changing GET routes. |
| R-04 | ComfyUI can be accidentally exposed by a bare `--listen` flag. | Critical | Corrected: keep ComfyUI on `127.0.0.1`; omit `--listen` or explicitly set the loopback IP. Never enable wildcard CORS. |
| R-05 | A same-subnet firewall rule does not distinguish visitors from household devices on the same subnet. | High | Corrected: require app auth or use a dedicated SSID/VLAN/ACL; do not rely on subnet allowlisting alone. |
| R-06 | Host identity/origin checks did not address DNS-rebinding/Host-header abuse. | High | Add Host allowlist and expected-origin validation; reject unexpected Host/Origin values. |
| R-07 | Stack offered several queue/database alternatives without choosing a low-complexity MVP. | Medium | Choose SQLite on local SSD with transactional claims, leases/heartbeats, and stale-job recovery; add services only when justified. |
| R-08 | 12 GB VRAM and 1 TB nominal storage were described, but actual GPU sharing with gaming and free disk space were not fully operationalized. | High | Add gaming-mode/pause policy, idle-vs-gaming benchmarks, and actual free-space measurement on each SSD. |
| R-09 | The legal checkpoint omitted the 2026 AI and cybersecurity laws. | High | Add current legal-review checkpoint for Law 134/2025/QH15 and Law 116/2025/QH15, alongside personal-data rules; no applicability conclusion is made here. |
| R-10 | Model selection, exact versions, licenses, and reproducible benchmark results remain unresolved. | Critical for feature release | Keep editing/video disabled until a specific model/workflow passes VRAM, reliability, and license gates. |

### 14.3 Release blockers (must pass before inviting other Wi-Fi users)

- [ ] Web app is reachable only on the intended private Wi-Fi/LAN; no WAN port-forward, tunnel, DMZ, or UPnP exposure exists.
- [ ] ComfyUI listens only on loopback; its UI, `/prompt`, `/history`, `/view`, and WebSocket/API routes are not directly reachable from client devices.
- [ ] App authentication is enabled; normal users cannot access another session's jobs/files or admin actions.
- [ ] HTTPS is used before reusable credentials/session cookies are accepted over a shared LAN; certificate trust has been tested on target phones.
- [ ] CSRF tokens, Origin/Referer checks, Host allowlist, upload allowlist, server-side quotas, queue depth caps, and disk watermarks are enforced.
- [ ] Approved fixed workflows only; no user workflow JSON, custom nodes, Python scripts, arbitrary file paths, or arbitrary URL fetches.
- [ ] Model weights/code/custom-node licenses and third-party outbound behavior have been reviewed.
- [ ] The chosen image model passes repeatable benchmarks on this actual PC. Editing/video remain feature-flagged off until their own gates pass.

### 14.4 Residual uncertainties

The plan is not implementation-ready until the router/AP, Wi-Fi adapter, host OS, exact free disk space, and selected model/workflow are known. This does not block a small network smoke test, but it does block promises about reachability, throughput, generation speed, editing quality, or video capability.

---

---

## References

1. NVIDIA — GeForce RTX 5070 family specifications: https://www.nvidia.com/vi-vn/geforce/graphics-cards/50-series/rtx-5070-family/
2. ComfyUI — Server HTTP and WebSocket routes: https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/comms_routes.mdx
3. ComfyUI — CLI arguments (`--listen` defaults and CORS flag): https://github.com/Comfy-Org/ComfyUI/blob/master/comfy/cli_args.py
4. OWASP — File Upload Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
5. OWASP — CSRF Prevention Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html
6. IETF RFC 8375 — Special-Use Domain `home.arpa`: https://datatracker.ietf.org/doc/html/rfc8375
