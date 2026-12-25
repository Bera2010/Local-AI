# Free AI Studio — ComfyUI, Blackwell (`sm_120`) & Home LAN Operations Runbook

> **NOTE (2026-12-24):** Stack decisions were finalized in [final_stack_decisions.md](final_stack_decisions.md). That file overrides any conflicting text below (ComfyUI Windows Portable + PyTorch cu130+, Qwen-Image 2.1 for image generate/edit, Qwen4-35B-A3B for chat, minimal testing).

- **Document ID:** `OPS-RUNBOOK-001`
- **Target Host:** `BERA` (`BERA\r4ind`) — **Microsoft Windows 11 Pro 26H2** (`EditionID: Professional`, Build `10.0.26300.10251`, verified post-upgrade `2026-12-24 22:00+07:00`)
- **Workspace Root:** `E:\Local-AI` (`KIOXIA-EXCERIA PLUS G3 SSD` 1 TB NVMe)
- **Active LAN Endpoint:** `https://192.168.1.192:8443` (SSID `ChowChow_5Ghz`, `192.168.1.0/24`)
- **Source Inputs:** [original_plan.md](file:///e:/Local-AI/docs/original_plan.md) · [host_audit.md](file:///e:/Local-AI/docs/host_audit.md) *(+ live post-reboot update)* · [plan_review_neon.md](file:///e:/Local-AI/docs/plan_review_neon.md)

---

## 1. Host Baseline & Hard Constraints Summary (`BERA`)

Every operational limit, script, and memory budget in this runbook is pinned to the measured hardware and software baseline of host **`BERA`** ([host_audit.md](file:///e:/Local-AI/docs/host_audit.md)). Do not substitute generic 12 GB VRAM or `C:` drive defaults.

### 1.1 Measured Hardware & OS Envelope

| Subsystem | Measured Host Fact (`BERA`) | Hard Operational Constraint |
| :--- | :--- | :--- |
| **OS & User Context** | **Microsoft Windows 11 Pro 26H2** (`EditionID: Professional`, 64-bit, Build `10.0.26300.10251`, upgraded from Home `2026-12-24 22:00+07:00`), user **`BERA\r4ind`**, default shell `IsAdmin = False`, Windows PowerShell `5.1` (`ExecutionPolicy = Undefined` / `Restricted`) | **100% native Windows process deployment** remains optimal for VRAM/RAM efficiency on the 12 GB RTX 5070 / 32 GiB DDR5 host (zero WSL2/Hyper-V VM memory overhead). Windows 11 Pro natively provides **`lusrmgr.msc`**, **Group Policy (`gpedit.msc`)**, and **BitLocker** for host hardening. Daily services run unprivileged (`IsAdmin = False`); all `.ps1` scripts must be **PowerShell 5.1-compatible**. |
| **CPU & Motherboard** | **Intel Core i5-13400F** (10C/16T: 6P + 4E, up to 4.6 GHz, 20 MiB L3, **no iGPU**) on **ASRock B760M Steel Legend WiFi** (BIOS `14.02`, **PCIe Gen 5 x16**) | Because the `-F` CPU has **no integrated GPU**, Windows 11 DWM and the `2560x1440` primary monitor run permanently on the RTX 5070. Full **PCIe Gen 5 x16** (~64 GB/s bidirectional) enables fast `--normalvram` weight streaming when needed. |
| **System RAM** | **32 GiB DDR5-4800** (`2 x 16 GiB` Kingston `KF548C38-16` Dual-Channel); `31.83 GiB` OS-visible, **`~16.20 GiB` free** at desktop baseline | OS and desktop apps consume `~15.6 GiB` at rest. ComfyUI CPU weight-offload and pinned-memory buffers must stay within a **`10–12 GiB` ceiling** (host total used `<= 28.0 GiB`) to avoid Windows pagefile thrashing. |
| **GPU & Usable VRAM** | **NVIDIA GeForce RTX 5070** (`12,227 MiB` / `11.94 GiB` physical GDDR7, **Blackwell `sm_120`** / Compute Cap `12.0`, Driver **`610.88`**, CUDA **`13.3`** UMD) | Desktop WDDM (`1,698 MiB` at `2560x1440`) + WDDM reservation (`~283 MiB`) leaves **`10,246 MiB` (`10.01 GiB`) actual usable free VRAM** at idle. Enforce **`concurrency = 1`**, Blackwell **PyTorch 2.7+ / CUDA 12.8+ (`cu128`)**, and per-model **`min_free_vram_mib <= 9,500 MiB`** (`<= 9.28 GiB`, leaving `>= 746 MiB` Windows DWM headroom). |
| **Active Network** | **Intel Wi-Fi 6E AX211 160MHz** (`MAC: 70-1A-B8-E5-29-87`) on SSID **`ChowChow_5Ghz`** (`802.11ax`, `5 GHz` Ch `153`, `80%` / `-65 dBm`, RX `576 Mbps` / TX `360 Mbps`), DHCP IP **`192.168.1.192/24`**, Gateway **`192.168.1.1`**, Profile **`Private`** | Lock DHCP reservation **`70-1A-B8-E5-29-87 -> 192.168.1.192`**. Bind ComfyUI strictly to `127.0.0.1:8188`; expose only HTTPS (`8443`) to `192.168.1.0/24` on the `Private` firewall profile. Standby wired NIC (`Realtek 2.5GbE`, `MAC: 9C-6B-00-0B-10-8B`) remains optional. |
| **Power & Standby** | Scheme **`Balanced`** (`381b4222-f694-41f0-9685-ff5bb260df2e`), **AC Sleep (`STANDBYIDLE`) = `0x00000000` (`0 s` / Never — RESOLVED live post-reboot)**, Hibernate = `Never` | **Resolved at OS level (`0 s / Never`)**: `BERA` no longer drops LAN clients after 15 minutes of local mouse/keyboard inactivity. Retain the worker's dedicated `SetThreadExecutionState` thread as **defense-in-depth** against future power-plan resets, plus Intel AX211 Wi-Fi power-saving disablement. |

### 1.2 Multi-Volume Storage Layout & Hard Watermarks

| Volume | Hardware | Formatted Total | Measured Free | Assigned Operational Role & Enforcement Policy |
| :---: | :--- | ---: | ---: | :--- |
| **`E:`** | `KIOXIA-EXCERIA PLUS G3` (NVMe) | `931.51 GiB` | **`804.94 GiB`** (`86.41%`) | **Primary AI Volume (`E:\Local-AI`)**: holds 100% of runtimes, caches, checkpoints, SQLite WAL database, backups, TLS certs, uploads, outputs, and rotating logs. |
| **`C:`** | `WD_BLACK SN770 500GB` (NVMe) | `464.00 GiB` | **`132.36 GiB`** (`28.53%`) | **OS Only — Zero AI Cache Policy**: all `uv`, `pip`, Hugging Face, PyTorch, npm, and temp directories **must** be redirected onto `E:\Local-AI\cache`. Worker monitors `C:` free space (`< 20.0 GiB` warning, `< 10.0 GiB` emergency pause). |
| **`D:`** | `SanDisk SDSSDH3 250G` (SATA) | `232.88 GiB` | `104.73 GiB` (`44.97%`) | **Untouched**: personal/games SATA SSD; excluded from Free AI Studio runtime. |

#### `E:` Free-Space Watermarks (with Hysteresis — Neon Review #12)

To prevent rapid queue pause/unpause oscillation near disk boundaries and protect the KIOXIA NVMe SLC cache, `shutil.disk_usage("E:\\")` watermarks enforce hysteresis:

| Watermark Tier | Policy Formula (`931.51 GiB` total) | Exact Free-Space Trigger | Net AI Usage Budget (from `804.94 GiB` free) | Automated System Action |
| :--- | :---: | :---: | :---: | :--- |
| **Normal Operation** | `> 20.0%` free | **`> 186.30 GiB`** free | Up to `618.64 GiB` | Queue accepts jobs normally; scheduled TTL retention runs on standard interval. |
| **Soft Warning (`20%`)** | `<= 20.0%` free | **`<= 186.30 GiB`** (`~200.04 GB`) | `618.64 GiB` consumed | Display Admin/UI low-disk banner; trigger immediate expired-job & orphan-staging reaper; warn before downloading new checkpoints. |
| **Hard Stop (`15%`)** | `<= 15.0%` free | **`<= 139.73 GiB`** (`~150.03 GB`) | `665.21 GiB` consumed | **Fail-closed for new writes**: reject new job submissions (`507 Insufficient Storage`) and block checkpoint downloads; finish active job cleanly. |
| **Hard-Stop Recovery (`16%`)** | `>= 16.0%` free | **`>= 149.04 GiB`** (`~160.03 GB`) | `<= 655.90 GiB` consumed | Clear hard-stop latch only after pruning/retention restores at least `9.31 GiB` above the `15%` floor. |

### 1.3 Canonical `E:\Local-AI` Directory Layout

```text
E:\Local-AI\
├── .env                         # Local secrets & RUNTIME_MODE (LAN_HTTPS | DEV_LOOPBACK_HTTP)
├── .venv\                       # Studio FastAPI + Worker venv (Python 3.15.1 or uv Python 3.12)
├── app\                         # FastAPI backend, SQLite queue worker, frontend static build
├── cache\                       # Mandatory redirection off C:\ (132.36 GiB free)
│   ├── comfy_temp\              # ComfyUI --temp-directory scratch space
│   ├── huggingface\             # HF_HOME
│   ├── npm\                     # NPM_CONFIG_CACHE
│   ├── pip\                     # PIP_CACHE_DIR
│   ├── tmp\                     # TEMP and TMP for Studio & ComfyUI processes
│   ├── torch\                   # TORCH_HOME (Inductor / TorchHub kernels)
│   └── uv\                      # UV_CACHE_DIR
├── config\
│   └── Caddyfile                # Optional Caddy TLS reverse-proxy configuration
├── data\                        # Private application state (NEVER served as static web root)
│   ├── certs\                   # root_ca_key.pem (ACL-locked), root_ca.pem, root_ca.cer, server.pem, server_key.pem
│   ├── db\                      # studio.sqlite3 (WAL mode: .sqlite3-wal, .sqlite3-shm)
│   │   └── backups\             # Online sqlite3.Connection.backup() snapshots
│   ├── inputs\                  # Sanitized, EXIF-stripped user uploads (random UUID filenames)
│   ├── logs\                    # Redacted RotatingFileHandler logs (api.log, worker.log) & benchmark CSVs
│   ├── outputs\                 # Ingested private outputs (<output_uuid>.png) moved out of ComfyUI output/
│   ├── quarantine\              # Reported outputs pending admin review/deletion
│   └── thumbs\                  # Compressed WebP gallery thumbnails (<output_uuid>.webp) for Wi-Fi uplink
├── docs\                        # Architecture specs, audits, and operational runbooks
├── models\                      # Centralized read-only model library referenced via extra_model_paths.yaml
│   ├── checkpoints\             # SDXL / monolithic .safetensors checkpoints
│   ├── clip\                    # Text encoders (CLIP-L, CLIP-G, T5-XXL FP8)
│   ├── loras\                   # Approved distilled/style LoRAs (e.g., SDXL-Lightning)
│   ├── unet\                    # Standalone diffusion models (e.g., Flux.1 Schnell FP8)
│   └── vae\                     # Approved VAEs (sdxl_vae_fp16fix.safetensors, ae.safetensors)
├── runtimes\
│   ├── comfyui\                 # Pinned ComfyUI git checkout + isolated .venv (Python 3.12 + cu128)
│   │   ├── input\               # Ephemeral per-job input staging (studio_in_<job_id>.png, wiped post-job)
│   │   └── output\              # Ephemeral per-job output staging (studio_job_<job_id>*, ingested & deleted)
│   └── python\                  # UV_PYTHON_INSTALL_DIR (isolated CPython 3.12 installation)
├── scripts\                     # PowerShell 5.1 bootstrap, one-time admin hardening, PKI & launchers
└── workflows\
    ├── models_manifest.json     # Authoritative multi-artifact SHA-256, license, and VRAM budget registry
    ├── sdxl_txt2img_base.json   # Fixed API-format ComfyUI JSON template (no user JSON allowed)
    └── sdxl_txt2img_base.spec.json # Parameter patching spec & bounds for sdxl_txt2img_base.json
```

---

## 2. Router & LAN Wi-Fi Setup (`ChowChow_5Ghz`)

### 2.1 Verify Windows 11 MAC Stability & `Private` Profile on `BERA`

If Windows 11 randomizes the Wi-Fi MAC address for `ChowChow_5Ghz`, the router DHCP reservation will break on reconnect, invalidating `https://192.168.1.192:8443` and TLS certificate IP SANs.

1. Open **Windows Settings > Network & internet > Wi-Fi > ChowChow_5Ghz**.
2. Confirm **Random hardware addresses** is set to **Off**.
3. Confirm **Network profile type** is set to **Private network**.
4. Verify in a non-elevated Windows PowerShell 5.1 terminal on `BERA`:

```powershell
$nic = Get-NetAdapter -Name "Wi-Fi"
$profile = Get-NetConnectionProfile -InterfaceIndex $nic.ifIndex
$ip = Get-NetIPAddress -InterfaceIndex $nic.ifIndex -AddressFamily IPv4

[PSCustomObject]@{
    Interface       = $nic.InterfaceDescription
    Status          = $nic.Status
    MacAddress      = $nic.MacAddress
    SSID            = $profile.Name
    NetworkCategory = $profile.NetworkCategory
    IPv4Address     = $ip.IPAddress
    PrefixLength    = $ip.PrefixLength
    PrefixOrigin    = $ip.PrefixOrigin
} | Format-List
```

Expected output before continuing:
- `Interface`: `Intel(R) Wi-Fi 6E AX211 160MHz`
- `MacAddress`: **`70-1A-B8-E5-29-87`**
- `SSID`: **`ChowChow_5Ghz`**
- `NetworkCategory`: **`Private`**
- `IPv4Address`: **`192.168.1.192`** (`PrefixLength: 24`)

### 2.2 Lock DHCP Reservation (`70-1A-B8-E5-29-87 -> 192.168.1.192`) on Router `192.168.1.1`

1. From `BERA`, open a browser to `http://192.168.1.1` (or `https://192.168.1.1`) and sign in to the router administration UI.
2. Navigate to **LAN / DHCP Server > Address Reservation** (or **Static Lease / Manual Assignment** depending on router firmware).
3. Add a permanent reservation with these exact parameters:
   - **MAC Address:** `70:1A:B8:E5:29:87` (or `70-1A-B8-E5-29-87`)
   - **Reserved IPv4 Address:** `192.168.1.192`
   - **Hostname / Description:** `BERA-AI-Studio`
4. *(Optional Local DNS)*: If the router includes a local DNS host override table (e.g., Asuswrt/OpenWrt/TP-Link Omada/pfSense), map **`ai-studio.home.arpa -> 192.168.1.192`**.
   - **Note on `BERA` DNS**: `BERA` currently uses Google Public DNS (`8.8.8.8`, `8.8.4.4`) rather than `192.168.1.1`. Unless client phones/laptops use `192.168.1.1` as their DNS resolver *and* the router serves `ai-studio.home.arpa`, always treat **`https://192.168.1.192:8443`** as the primary canonical LAN URL.
5. Apply/save router DHCP changes, then verify lease renewal from `BERA`'s local console:

```powershell
ipconfig /renew "Wi-Fi"
netsh wlan show interfaces
```

Confirm IPv4 remains **`192.168.1.192`** and gateway remains **`192.168.1.1`**.

### 2.3 Verify AP / Client Isolation Is Disabled & Cross-Band Bridging Works

While logged into router `192.168.1.1`:

1. **Main Trusted SSIDs (`ChowChow_5Ghz` and companion `2.4 GHz` SSID)**:
   - Open **Wireless > Professional / Advanced Settings** for both `5 GHz` and `2.4 GHz` radios.
   - Ensure **AP Isolation** (also labeled **Client Isolation**, **Wireless Isolation**, or **Set AP Isolated**) is **Disabled / Off**.
   - Confirm both `2.4 GHz` and `5 GHz` trusted SSIDs bridge into the same `192.168.1.0/24` LAN bridge (no L2 filter blocking wireless-to-wireless frames between bands).
2. **Guest Wi-Fi Networks**:
   - Keep **Guest Network Access Intranet / Local LAN** set to **Off / Blocked** so untrusted visitors on Guest Wi-Fi cannot reach `192.168.1.192`.
   - If visitors or extended household members ever use `ChowChow_5Ghz` directly, enforce the Free AI Studio **App Access Gate (invite code / PIN + session auth)** at all times — never rely on the Wi-Fi WPA2 password alone as user authentication ([original_plan.md](file:///e:/Local-AI/docs/original_plan.md) §4.4).

### 2.4 Verify Zero WAN Exposure (Port-Forwarding, DMZ, UPnP)

Still in the router UI at `192.168.1.1`, perform and record these four WAN isolation checks:

1. **Port Forwarding / Virtual Servers**: Confirm **zero rules** forward any external port to `192.168.1.192` (especially ports `80`, `443`, `8000`, `8188`, `8443`).
2. **DMZ Host**: Confirm **DMZ** is **Disabled** (and never pointed at `192.168.1.192`).
3. **UPnP (Universal Plug and Play)**:
   - Inspect the router's **UPnP Active Port Mapping Table**: verify `192.168.1.192` has **zero** dynamic mappings for `8443`, `8000`, or `8188`.
   - Disable router UPnP entirely unless explicitly required by a household game console.
4. **IPv6 Firewall**: Because `ChowChow_5Ghz` has global IPv6 connectivity (`IPv6Connectivity: Internet`), confirm the router's **IPv6 SPI Firewall** is **Enabled** (default-deny inbound WAN->LAN IPv6) and bind Free AI Studio strictly to IPv4 `192.168.1.192` + `127.0.0.1` (not wildcard `[::]`).

### 2.5 Room-by-Room Cross-Band Reachability & Throughput Test Procedure

Run this validation matrix once the HTTPS listener (`192.168.1.192:8443`) and firewall rule (Section 4.1) are active, testing from the **exact physical rooms** where phones, tablets, and laptops will be used.

#### Step 1 — Pre-Check Host Wi-Fi Link Quality on `BERA`

```powershell
netsh wlan show interfaces | Select-String "SSID|Band|Channel|Receive rate|Transmit rate|Signal"
```

Baseline reference on `BERA`: `ChowChow_5Ghz`, `5 GHz` Ch `153`, `80%` signal, `576 Mbps` RX / `360 Mbps` TX. If `BERA` signal drops below `60%` (`-73 dBm`) or TX rate drops below `150 Mbps`, reposition the desktop Wi-Fi antenna pod (`ASRock B760M Steel Legend WiFi` external SMA antenna) or connect the onboard `Realtek 2.5GbE` port (`9C-6B-00-0B-10-8B`) to the router.

#### Step 2 — Execute Room & Radio-Band Matrix

Test at least **one phone on `5 GHz` (`ChowChow_5Ghz`)**, **one device forced onto `2.4 GHz`** (to prove cross-band router bridging), and **one phone with Wi-Fi turned OFF (4G/5G cellular data)**:

| Test Case | Client Network State | Action Performed on Client | Required Pass Criteria |
| :--- | :--- | :--- | :--- |
| **T-NET-01 (Same-Band 5 GHz)** | Phone/Laptop on `ChowChow_5Ghz` (`5 GHz`), Primary Room & Far Bedroom | Open `https://192.168.1.192:8443/api/health` and UI home screen | Loads with **zero TLS warning**; UI interactive in `< 1.0 s`. |
| **T-NET-02 (Cross-Band 2.4 GHz -> 5 GHz)** | Phone/Tablet on trusted `2.4 GHz` SSID (`192.168.1.0/24`) | Open `https://192.168.1.192:8443/api/health` and submit/download 1 image | Router bridges `2.4 GHz <-> 5 GHz` cleanly; job succeeds and downloads intact. |
| **T-NET-03 (LAN Throughput)** | Phone/Laptop in farthest intended room | Upload a `5–10 MB` PNG (Phase 2/test route) and download a `10–20 MB` output batch | Upload achieves **`>= 15 Mbps`** (`< 5 s` for 8 MB); download achieves **`>= 25 Mbps`** (`< 4 s` for 10 MB) with zero stalled sockets. |
| **T-NET-04 (Internal Port Isolation)** | Phone/Laptop on `ChowChow_5Ghz` | Navigate to `http://192.168.1.192:8188` (ComfyUI) and `http://192.168.1.192:8000` (Dev/Internal API) | **Connection refused / timed out** on both ports (`8188` and `8000` completely unreachable from LAN). |
| **T-NET-05 (Guest / Cellular Isolation)** | Phone with **Wi-Fi OFF** (mobile data) and Phone on **Guest Wi-Fi** | Attempt `https://192.168.1.192:8443` and `https://<Home-Public-WAN-IP>:8443` | **100% unreachable / connection timeout**. |
| **T-NET-06 (Reboot Persistence)** | Reboot `BERA` and toggle router Wi-Fi | Re-open `https://192.168.1.192:8443` from phone | `BERA` reacquires `192.168.1.192` via DHCP reservation automatically. |

---

## 3. Local HTTPS PKI & Mobile Device Certificate Trust (Zero Browser Warnings)

### 3.1 Resolving the HTTPS / `Secure` Cookie Transport Rule (Neon Review #4)

Modern mobile and desktop browsers **silently discard** cookies carrying the `Secure` attribute over plain `http://192.168.1.192:port`, breaking session login and CSRF protection. At the same time, training household users to click *"Advanced -> Proceed to 192.168.1.192 (unsafe)"* defeats TLS MITM protection on shared Wi-Fi.

Free AI Studio enforces two mutually exclusive runtime modes via `RUNTIME_MODE` in `E:\Local-AI\.env`:

| Mode (`RUNTIME_MODE`) | Allowed Bind Address | Session Cookie Name & Attributes | Intended Use |
| :--- | :--- | :---: | :--- |
| **`DEV_LOOPBACK_HTTP`** | **`127.0.0.1:8000` ONLY** (startup crashes if bound to `0.0.0.0` or `192.168.1.192`) | **`studio_session`** (`Secure=False`, `HttpOnly=True`, `SameSite=Lax`, `Path=/`) | Local developer debugging on `BERA` itself before certs are installed. Unreachable from Wi-Fi. |
| **`LAN_HTTPS`** *(Default for LAN)* | **`192.168.1.192:8443`** and **`127.0.0.1:8443`** | **`__Host-studio_session`** (**`Secure=True`**, `HttpOnly=True`, `SameSite=Lax`, `Path=/`, no `Domain`) | All multi-device phone/tablet/laptop usage on `ChowChow_5Ghz`, backed by a locally trusted Root CA. |

### 3.2 Generating ECDSA P-256 `root_ca.cer` and `server.pem` on `E:\Local-AI\data\certs`

Apple iOS/iPadOS Safari enforces strict X.509 certificate rules that reject many naive self-signed certs:
1. You **cannot** install trust directly on a self-signed leaf certificate without a separate CA certificate (`CA:TRUE` on Root CA, `CA:FALSE` on `server.pem`).
2. Leaf certificate validity **must not exceed 397 days** (we use **ECDSA P-256** with **365 days** for `server.pem`, and **10 years / 3,650 days** for `root_ca.pem` / `root_ca.cer`).
3. Common Name (`CN`) is ignored; every IP and hostname **must** appear in `subjectAltName` (`SAN`), and `extendedKeyUsage` must contain `serverAuth`.

#### Required SAN Inventory for `server.pem`

- `IP:192.168.1.192` *(Reserved LAN IP of `BERA` on `ChowChow_5Ghz`)*
- `IP:127.0.0.1` *(Localhost IPv4 loopback on `BERA`)*
- `IP:::1` *(Localhost IPv6 loopback on `BERA`)*
- `DNS:localhost`
- `DNS:bera` *(Windows NetBIOS/short hostname)*
- `DNS:bera.local` *(mDNS hostname)*
- `DNS:ai-studio.home.arpa` *(RFC 8375 optional router local DNS alias)*

#### Deterministic PKI Generation Script (`E:\Local-AI\scripts\generate_local_pki.py`)

Run `E:\Local-AI\scripts\generate_local_pki.py` once inside the Studio backend environment (`E:\Local-AI\.venv`, requiring `cryptography>=44.0.0`) to generate **ECDSA P-256** `root_ca_key.pem`, `root_ca.pem`, `root_ca.cer` (DER format compatible with Windows, iOS, and Android), `server_key.pem`, and `server.pem`:

```powershell
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path "E:\Local-AI\data\certs" | Out-Null

# Run ECDSA P-256 PKI generator (E:\Local-AI\scripts\generate_local_pki.py) inside Studio .venv
& "E:\Local-AI\.venv\Scripts\python.exe" -c @"
import datetime, ipaddress, pathlib
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

cert_dir = pathlib.Path(r'E:\Local-AI\data\certs')
now = datetime.datetime.now(datetime.timezone.utc)

# 1. Generate Local Root CA (ECDSA P-256, 10-year validity, CA:TRUE)
ca_key = ec.generate_private_key(ec.SECP256R1())
ca_subject = x509.Name([
    x509.NameAttribute(NameOID.COUNTRY_NAME, 'VN'),
    x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Free AI Studio Local LAN'),
    x509.NameAttribute(NameOID.COMMON_NAME, 'Free AI Studio Local Root CA (BERA)'),
])
ca_cert = (
    x509.CertificateBuilder()
    .subject_name(ca_subject)
    .issuer_name(ca_subject)
    .public_key(ca_key.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(now - datetime.timedelta(minutes=5))
    .not_valid_after(now + datetime.timedelta(days=3650))
    .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
    .add_extension(
        x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True,
            crl_sign=True, encipher_only=False, decipher_only=False
        ),
        critical=True,
    )
    .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
    .sign(ca_key, hashes.SHA256())
)

# 2. Generate Server Leaf Certificate (ECDSA P-256, 365 days <= Apple 397-day limit, CA:FALSE)
srv_key = ec.generate_private_key(ec.SECP256R1())
srv_subject = x509.Name([
    x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Free AI Studio Local LAN'),
    x509.NameAttribute(NameOID.COMMON_NAME, '192.168.1.192'),
])
sans = x509.SubjectAlternativeName([
    x509.IPAddress(ipaddress.IPv4Address('192.168.1.192')),
    x509.IPAddress(ipaddress.IPv4Address('127.0.0.1')),
    x509.IPAddress(ipaddress.IPv6Address('::1')),
    x509.DNSName('localhost'),
    x509.DNSName('bera'),
    x509.DNSName('bera.local'),
    x509.DNSName('ai-studio.home.arpa'),
])
srv_cert = (
    x509.CertificateBuilder()
    .subject_name(srv_subject)
    .issuer_name(ca_subject)
    .public_key(srv_key.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(now - datetime.timedelta(minutes=5))
    .not_valid_after(now + datetime.timedelta(days=365))
    .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
    .add_extension(
        x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=False,
            crl_sign=False, encipher_only=False, decipher_only=False
        ),
        critical=True,
    )
    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    .add_extension(sans, critical=False)
    .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
    .sign(ca_key, hashes.SHA256())
)

(cert_dir / 'root_ca_key.pem').write_bytes(
    ca_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
)
(cert_dir / 'root_ca.pem').write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
(cert_dir / 'root_ca.cer').write_bytes(ca_cert.public_bytes(serialization.Encoding.DER))
(cert_dir / 'server_key.pem').write_bytes(
    srv_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
)
# Fullchain PEM (leaf + root CA)
(cert_dir / 'server.pem').write_bytes(
    srv_cert.public_bytes(serialization.Encoding.PEM) + ca_cert.public_bytes(serialization.Encoding.PEM)
)
print('Generated ECDSA P-256 PKI files in', cert_dir)
"@

# Lock private key NTFS ACLs strictly to BERA\r4ind, SYSTEM, and Administrators
icacls.exe "E:\Local-AI\data\certs\root_ca_key.pem" /inheritance:r /grant:r "BERA\r4ind:(R,W)" "NT AUTHORITY\SYSTEM:(F)" "BUILTIN\Administrators:(F)" | Out-Null
icacls.exe "E:\Local-AI\data\certs\server_key.pem"  /inheritance:r /grant:r "BERA\r4ind:(R,W)" "NT AUTHORITY\SYSTEM:(F)" "BUILTIN\Administrators:(F)" | Out-Null

# Print SHA-256 fingerprint of root_ca.cer for out-of-band mobile verification
Write-Host "`nVerify this SHA-256 thumbprint when trusting root_ca.cer on phones:" -ForegroundColor Cyan
$certObj = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2("E:\Local-AI\data\certs\root_ca.cer")
[PSCustomObject]@{
    Subject      = $certObj.Subject
    NotAfter     = $certObj.NotAfter
    SHA1Thumb    = $certObj.Thumbprint
    FileSHA256   = (Get-FileHash -Path "E:\Local-AI\data\certs\root_ca.cer" -Algorithm SHA256).Hash
} | Format-List
```

> [!CAUTION]
> **Never distribute or expose `root_ca_key.pem` or `server_key.pem`.** Only **`E:\Local-AI\data\certs\root_ca.cer`** (or `root_ca.pem`, the public CA certificate) is copied to phones, tablets, and LAN laptops. Always compare the displayed `SHA1Thumb` / `FileSHA256` fingerprint on `BERA`'s monitor before tapping *Trust* on a client device.

### 3.3 Step-by-Step Root CA Trust Installation by Client OS

#### A. Windows 11 (`BERA` Host & Household Windows Laptops)

- **On `BERA` (Machine-wide trust, executed automatically by `setup_admin_once.ps1` in Section 4.1)**:
  ```powershell
  Import-Certificate -FilePath "E:\Local-AI\data\certs\root_ca.cer" -CertStoreLocation "Cert:\LocalMachine\Root"
  ```
- **On a Household Windows 11 Laptop (No Admin required — Current User store)**:
  1. Copy `root_ca.cer` to the laptop (via USB drive or initial download, then verify `Get-FileHash root_ca.cer -Algorithm SHA256` matches `BERA`).
  2. Run in standard PowerShell:
     ```powershell
     Import-Certificate -FilePath "$HOME\Downloads\root_ca.cer" -CertStoreLocation "Cert:\CurrentUser\Root"
     ```
     *(Click **Yes** on the Windows Security thumbprint confirmation dialog after matching the thumbprint against `BERA`.)*
  3. Restart Chrome / Edge, navigate to **`https://192.168.1.192:8443`**, and confirm the padlock/tune icon reports **Connection is secure** with zero certificate warnings.
  4. *(Firefox users only)*: Open `about:config` in Firefox and verify `security.enterprise_roots.enabled` is set to **`true`** (default on Windows 11).

#### B. Apple iOS / iPadOS (iPhone & iPad — Two Mandatory Steps!)

iOS requires **both** installing the configuration profile **and** enabling full root trust in *About > Certificate Trust Settings*:

1. **Download the Root CA Profile in Safari**:
   - Transfer `root_ca.cer` to the iPhone/iPad (via USB/Files, AirDrop, or by opening Safari to the Studio's public cert bootstrap link / local transfer). **Important:** If downloading via browser on iOS, you **must use Safari** (Chrome on iOS will save `.cer` as a plain file rather than staging a system configuration profile).
   - Tap **Allow** on *"This website is trying to download a configuration profile"* -> wait for **"Profile Downloaded"** -> tap **Close**.
   - *(If transferred to the Files app instead, open **Files**, tap `root_ca.cer`, and iOS will display **"Profile Downloaded"**.)*
2. **Step 1 — Install the Downloaded Profile**:
   - Open **Settings > General > VPN & Device Management**.
   - Under **Downloaded Profile**, tap **Free AI Studio Local Root CA (BERA)**.
   - Tap **More Details** and visually confirm the fingerprint matches `BERA`, then go back and tap **Install** (top-right).
   - Enter the iPhone/iPad lock-screen passcode -> tap **Install** -> tap **Install** on the bottom confirmation sheet -> tap **Done**.
3. **Step 2 — Enable Full Trust for Root Certificate (DO NOT SKIP)**:
   - Open **Settings > General > About** and scroll all the way to the bottom to tap **Certificate Trust Settings**.
   - Under **Enable Full Trust for Root Certificates**, locate **Free AI Studio Local Root CA (BERA)** and toggle the switch **ON** (green).
   - Tap **Continue** on the root certificate warning dialog.
4. **Verify**:
   - Force-close and reopen Safari -> visit **`https://192.168.1.192:8443`**.
   - Confirm zero *"This Connection Is Not Private"* warning appears, log in with an invite code/PIN, refresh the page, and confirm the `Secure` session cookie persists.

#### C. Android (Pixel / AOSP & Samsung One UI)

1. Copy `root_ca.cer` onto the Android phone (`Downloads` folder) and verify its SHA-256 hash or certificate details.
2. **Standard Android 13–16 (Pixel / Motorola / Xiaomi / AOSP)**:
   - Open **Settings > Security & privacy > More security settings > Encryption & credentials > Install a certificate > CA certificate**.
   - On the *"Your data won't be private"* warning prompt, tap **Install anyway**.
   - Authenticate with your device PIN, pattern, or fingerprint.
   - Select **`root_ca.cer`** from `Downloads` -> toast confirms **"CA certificate installed"**.
3. **Samsung Galaxy (One UI 6 / 7 / 8 path)**:
   - Open **Settings > Security and privacy > More security settings > Encryption and credentials > Install a certificate > CA certificate** *(or **Install from device storage > CA certificate** on older One UI)* -> tap **Install anyway** -> authenticate -> select **`root_ca.cer`**.
4. **Verify**:
   - Open Chrome on Android -> navigate to **`https://192.168.1.192:8443`**.
   - Tap the site info icon next to the URL bar -> **Connection is secure** (zero `NET::ERR_CERT_AUTHORITY_INVALID` prompt).

### 3.4 Optional Upgrade Path: Caddy Local HTTPS Reverse Proxy

For Phase 1 MVP, Uvicorn can terminate TLS directly on `192.168.1.192:8443` using `--ssl-certfile E:\Local-AI\data\certs\server.pem --ssl-keyfile E:\Local-AI\data\certs\server_key.pem` (with `TRUST_LOCAL_PROXY=false`).

When upgrading to **Caddy** for HTTP/2 multiplexing, graceful TLS reloads, and static asset compression in front of a loopback-only FastAPI server (`127.0.0.1:8000`):

1. **Install Caddy via `winget`**:
   ```powershell
   winget install --id CaddyServer.Caddy -e --accept-package-agreements --accept-source-agreements
   ```
2. **Create `E:\Local-AI\config\Caddyfile`** (binding strictly to `192.168.1.192:8443` and `127.0.0.1:8443` using our trusted `server.pem` and `server_key.pem` so mobile devices do not need to install a second CA):
   ```caddyfile
   {
   	admin 127.0.0.1:2019
   	auto_https disable_redirects
   	storage file_system {
   		root E:/Local-AI/data/caddy
   	}
   }

   https://192.168.1.192:8443, https://127.0.0.1:8443, https://[::1]:8443, https://localhost:8443, https://bera:8443, https://bera.local:8443, https://ai-studio.home.arpa:8443 {
   	bind 192.168.1.192 127.0.0.1
   	tls E:/Local-AI/data/certs/server.pem E:/Local-AI/data/certs/server_key.pem

   	request_body {
   		max_size 25MB
   	}

   	reverse_proxy 127.0.0.1:8000 {
   		header_up Host {http.request.hostport}
   		header_up X-Real-IP {remote_host}
   	}
   }
   ```
3. **Configure FastAPI Trusted-Proxy Isolation (`E:\Local-AI\.env`)**:
   - Set `RUNTIME_MODE=LAN_HTTPS`
   - Set `BIND_HOST=127.0.0.1` and `BIND_PORT=8000`
   - Set **`TRUST_LOCAL_PROXY=true`**
   - **Security Rule (Neon Review #4 & #5)**: When `TRUST_LOCAL_PROXY=true`, FastAPI honors `X-Forwarded-For` and `X-Forwarded-Proto` **exclusively** when the immediate TCP socket peer (`request.client.host`) is `127.0.0.1` (or `::1`). Any request arriving from a non-loopback peer with `X-Forwarded-*` headers must have those headers stripped/ignored so LAN clients cannot spoof `127.0.0.1` to bypass per-IP login rate limits or admin recovery rules.

---

## 4. One-Time Elevated Windows Host Hardening vs. Non-Admin Daily Runtime

### 4.1 One-Time Elevated Host Setup (`E:\Local-AI\scripts\setup_admin_once.ps1`)

Daily Free AI Studio processes (`FastAPI`, `Worker`, `ComfyUI`, `Caddy`) **never** run as Administrator. Only three Windows OS operations require UAC elevation once:
1. Creating the scoped Windows Defender Firewall rule for TCP `8443` (`Private` profile, `192.168.1.0/24` only) and auditing that ports `8188` and `8000` have **no** inbound allow rules.
2. Trusting `E:\Local-AI\data\certs\root_ca.cer` in `Cert:\LocalMachine\Root` on `BERA`.
3. Confirming AC standby remains disabled (`STANDBYIDLE = 0x00000000` / Never) and disabling Intel AX211 Wi-Fi adapter power-saving disconnects.

Save the following script to **`E:\Local-AI\scripts\setup_admin_once.ps1`** and run it once from an **elevated (`Run as Administrator`) Windows PowerShell 5.1** prompt:

```powershell
#Requires -RunAsAdministrator
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Write-Host "=== Free AI Studio: One-Time Elevated Host Hardening (BERA - Windows 11 Pro) ===" -ForegroundColor Cyan

# 1. Confirm Wi-Fi adapter is on ChowChow_5Ghz and marked Private
$wifiNic = Get-NetAdapter -Name "Wi-Fi" -ErrorAction Stop
$netProf = Get-NetConnectionProfile -InterfaceIndex $wifiNic.ifIndex -ErrorAction Stop
if ($netProf.NetworkCategory -ne "Private") {
    throw "ABORT: Network '$($netProf.Name)' is '$($netProf.NetworkCategory)', not 'Private'. Refuse to open firewall rules on Public networks."
}
Write-Host "[OK] Active Wi-Fi '$($netProf.Name)' (MAC $($wifiNic.MacAddress)) is classified as Private." -ForegroundColor Green

# 2. Replace scoped Inbound Firewall Rule for LAN HTTPS (TCP 8443 ONLY, 192.168.1.0/24 ONLY, Private Profile ONLY)
$ruleName = "FreeAIStudio-LAN-HTTPS-8443"
Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule

New-NetFirewallRule `
    -DisplayName $ruleName `
    -Description "Allow Free AI Studio HTTPS (8443) strictly from home LAN 192.168.1.0/24 on Private profile" `
    -Direction Inbound `
    -Action Allow `
    -Enabled True `
    -Profile Private `
    -Protocol TCP `
    -LocalAddress 192.168.1.192 `
    -LocalPort 8443 `
    -RemoteAddress 192.168.1.0/24 | Out-Null

Write-Host "[OK] Scoped Windows Defender Firewall rule '$ruleName' installed (TCP 8443, Local 192.168.1.192, Remote 192.168.1.0/24, Private)." -ForegroundColor Green

# 3. Audit ports 8188 (ComfyUI) and 8000 (Internal/Dev API): assert ZERO inbound Allow rules exist
$forbiddenPorts = @("8188", "8000")
$dangerousRules = Get-NetFirewallPortFilter -Protocol TCP | Where-Object {
    $_.LocalPort -in $forbiddenPorts
} | ForEach-Object {
    Get-NetFirewallRule -AssociatedNetFirewallPortFilter $_
} | Where-Object {
    $_.Direction -eq "Inbound" -and $_.Action -eq "Allow" -and $_.Enabled -eq "True"
}

if ($dangerousRules) {
    Write-Warning "Found unexpected Inbound ALLOW firewall rules on internal ports 8188/8000:"
    $dangerousRules | Select-Object Name, DisplayName, Profile | Format-Table -AutoSize
    throw "SECURITY BLOCK: Disable or remove inbound allow rules on ports 8188/8000 before launching Free AI Studio."
}
Write-Host "[OK] Verified ZERO enabled Inbound Allow firewall rules exist for TCP 8188 (ComfyUI) and TCP 8000 (Internal API)." -ForegroundColor Green

# 4. Install Local Root CA into BERA LocalMachine Trusted Root Certification Authorities (if generated)
$caPath = "E:\Local-AI\data\certs\root_ca.cer"
if (Test-Path $caPath) {
    Import-Certificate -FilePath $caPath -CertStoreLocation "Cert:\LocalMachine\Root" | Out-Null
    Write-Host "[OK] Imported '$caPath' into Cert:\LocalMachine\Root." -ForegroundColor Green
} else {
    Write-Warning "Cert '$caPath' not generated yet. Re-run Import-Certificate after running scripts\generate_local_pki.py."
}

# 5. Disable Intel Wi-Fi 6E AX211 Selective Suspend / Power-Save Disconnects while on AC power
Disable-NetAdapterPowerManagement -Name "Wi-Fi" -NoRestart -ErrorAction SilentlyContinue
# Set Wireless Adapter Power Saving Mode to Maximum Performance (0) on AC power in active Balanced scheme
powercfg /setacvalueindex SCHEME_CURRENT 19cbb8fa-5279-450e-9fac-8a3d5fedd0c1 12bbebe6-58d6-4636-95bb-3217ef867c1a 0
powercfg /setactive SCHEME_CURRENT
Write-Host "[OK] Configured Intel Wi-Fi 6E AX211 for Maximum Performance on AC power." -ForegroundColor Green

# 6. Confirm AC Standby remains Never (0x00000000) while keeping 15-min monitor power-off
powercfg /change standby-timeout-ac 0
powercfg /change monitor-timeout-ac 15
Write-Host "[OK] Verified AC Standby = NEVER (0x00000000); Monitor turn-off = 15 min." -ForegroundColor Green
```

### 4.2 Power & Wi-Fi Sleep Posture (`STANDBYIDLE = 0x00000000` — Resolved + Defense-in-Depth)

Initial [host_audit.md](file:///e:/Local-AI/docs/host_audit.md) §2.6 flagged `STANDBYIDLE = 900 seconds` (15 minutes) on `BERA`'s `Balanced` power scheme (`381b4222-f694-41f0-9685-ff5bb260df2e`), which would sever Wi-Fi access after 15 minutes of local mouse/keyboard inactivity. **Post-reboot verification (`2026-12-24 22:00+07:00`) confirmed the owner has already set AC Sleep (`STANDBYIDLE`) to `0x00000000` (`0 seconds` / Never).**

Operators maintain reliable LAN availability across three layers:

1. **Layer 1 — OS AC Standby Disabled (`RESOLVED`: `0x00000000` / Never)**:
   - `BERA` stays online on `https://192.168.1.192:8443` for household phones/tablets even during idle periods, while the RTX 5070 rests in zero-RPM fan state (`~36.7 W`) and the 1440p monitor powers off independently.
   - Verify current AC standby value anytime without elevation:
     ```powershell
     powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE | Select-String "Current AC Power Setting Index"
     # Expected: Current AC Power Setting Index: 0x00000000
     ```
2. **Layer 2 — Worker `SetThreadExecutionState` Wake Lock (Retained as Defense-in-Depth)**:
   - Even with `STANDBYIDLE = 0`, Windows feature updates, GPU driver tools, or temporary power-saver switches can re-introduce an AC sleep timer.
   - Because Win32 `SetThreadExecutionState` is **per-thread state** (calling it inside a transient `asyncio` thread-pool worker drops the wake lock when that thread recycles — [plan_review_neon.md](file:///e:/Local-AI/docs/plan_review_neon.md) #12), the Studio GPU worker still maintains **one dedicated persistent daemon OS thread** (`WakeLockThread`):
     - Whenever `queued_or_running_jobs > 0`, `WakeLockThread` holds `ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)` (`ES_CONTINUOUS | ES_SYSTEM_REQUIRED`, omitting `ES_DISPLAY_REQUIRED` so the monitor still sleeps).
     - When the queue drains to `0`, `WakeLockThread` resets `SetThreadExecutionState(0x80000000)` (`ES_CONTINUOUS`).
3. **Layer 3 — Intel Wi-Fi 6E AX211 Power-Saving Check**:
   - Step 5 of `setup_admin_once.ps1` disables NIC selective suspend (`Disable-NetAdapterPowerManagement -Name "Wi-Fi"`) and forces *Wireless Adapter Settings -> Power Saving Mode -> Maximum Performance (`0`)* on AC power so the `AX211` never drops multicast ARP or high-latency Wi-Fi 6 TWT sleep frames while awaiting LAN requests.

### 4.3 Non-Admin Daily Runtime & Optional `BERA\ai-worker` Account Isolation

#### Mandatory Standard-User Rule (`BERA\r4ind`, `IsAdmin = False`)

Every daily launcher script (`start_comfyui_loopback.ps1`, `start_studio.ps1`) **must** begin with an elevation guard that refuses to start if launched from an Administrator window:

```powershell
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if ($isAdmin) {
    throw "SECURITY POLICY VIOLATION: Do NOT run ComfyUI or Free AI Studio as Administrator. Open a standard user PowerShell window."
}
```

#### Optional Defense-in-Depth: Dedicated Local Standard Account (`BERA\ai-worker`)

Because ComfyUI executes Python model loaders (and, in future phases, any reviewed custom node), running ComfyUI under a dedicated standard local user **`BERA\ai-worker`** prevents the inference process from reading `C:\Users\r4ind` (browser session cookies, SSH keys, personal documents) or tampering with `E:\Local-AI\.env`, `E:\Local-AI\data\db\studio.sqlite3`, and `E:\Local-AI\data\certs\root_ca_key.pem`:

```powershell
# Run ONCE in an elevated PowerShell 5.1 prompt if enabling OS-account isolation for ComfyUI:
$pw = Read-Host "Enter a strong local password for BERA\ai-worker" -AsSecureString
New-LocalUser -Name "ai-worker" -Password $pw -FullName "Free AI Studio ComfyUI Worker" -PasswordNeverExpires -UserMayNotChangePassword
# Confirm ai-worker is ONLY in 'Users' (NEVER 'Administrators')
Add-LocalGroupMember -Group "Users" -Member "ai-worker" -ErrorAction SilentlyContinue

# Grant Read & Execute ONLY on ComfyUI code, Python 3.12 runtime, and centralized Models
icacls.exe "E:\Local-AI\runtimes\python"  /grant "BERA\ai-worker:(OI)(CI)(RX)"
icacls.exe "E:\Local-AI\runtimes\comfyui" /grant "BERA\ai-worker:(OI)(CI)(RX)"
icacls.exe "E:\Local-AI\models"           /grant "BERA\ai-worker:(OI)(CI)(RX)"

# Grant Modify ONLY on ComfyUI transient staging and redirected cache folders
icacls.exe "E:\Local-AI\runtimes\comfyui\input"  /grant "BERA\ai-worker:(OI)(CI)(M)"
icacls.exe "E:\Local-AI\runtimes\comfyui\output" /grant "BERA\ai-worker:(OI)(CI)(M)"
icacls.exe "E:\Local-AI\cache"                   /grant "BERA\ai-worker:(OI)(CI)(M)"

# Explicitly deny ai-worker access to Studio .env secrets, private DB/logs/backups, TLS private keys, and user outputs
if (Test-Path "E:\Local-AI\.env") {
    icacls.exe "E:\Local-AI\.env" /deny "BERA\ai-worker:(F)"
}
icacls.exe "E:\Local-AI\data"   /deny "BERA\ai-worker:(OI)(CI)(F)"
icacls.exe "E:\Local-AI\config" /deny "BERA\ai-worker:(OI)(CI)(F)"
```

*(Windows 11 Pro Hardening Advantages on `BERA`: With **`EditionID: Professional`** active, you can inspect and manage `BERA\ai-worker` visually in **`lusrmgr.msc`**, assign `BERA\ai-worker` to **Deny log on locally** and **Deny access to this computer from the network** inside **`gpedit.msc`** (`Computer Configuration > Windows Settings > Security Settings > Local Policies > User Rights Assignment`) so it cannot be used for interactive desktop or SMB logins, and optionally enable **BitLocker** on `E:` (`KIOXIA-EXCERIA PLUS G3`) to encrypt `root_ca_key.pem`, `studio.sqlite3`, and private media at rest.)*

---

## 5. Greenfield ComfyUI + Blackwell (`sm_120`) Installation on `E:\Local-AI`

### 5.1 Why Two Isolated Python Environments Are Mandatory on `BERA`

Host audit §2.7 confirmed that only **`C:\Python315\python.exe` (Python `3.15.1`)** is installed globally on `BERA`, and zero AI runtimes exist yet:

1. **Free AI Studio Backend (`E:\Local-AI\.venv`)**: FastAPI, Uvicorn, SQLite (`sqlite3` stdlib), Pydantic, and pure-Python/ABI3 cryptography wheels run cleanly on system Python `3.15.1` (or `uv`-managed Python `3.12` if binary wheel parity is preferred).
2. **ComfyUI Inference Engine (`E:\Local-AI\runtimes\comfyui\.venv`)**:
   - **MUST use isolated Python `3.12`** provisioned via `uv` (`E:\Local-AI\runtimes\python`). PyTorch CUDA wheels, `torchvision`, `torchaudio`, `safetensors`, `kornia`, `scipy`, and `spandrel` do **not** publish prebuilt Windows binary wheels for bleeding-edge Python `3.15.1`; pointing `pip` at `C:\Python315` triggers source builds that fail immediately without Visual Studio C++ + CUDA `nvcc`.
   - **MUST use PyTorch `2.7.0+` built with CUDA `12.8+` (`cu128` or newer)** ([plan_review_neon.md](file:///e:/Local-AI/docs/plan_review_neon.md) #13). The **RTX 5070** uses NVIDIA **Blackwell (`sm_120`, Compute Capability `12.0`)** backed by Driver `610.88` (CUDA `13.3` UMD). Older PyTorch wheel indexes (`cu118`, `cu121`, `cu124`, `cu126`) omit `sm_120` cubin/PTX kernels and crash on the first tensor op with:
     `RuntimeError: CUDA error: no kernel image is available for execution on the device`.

### 5.2 Step-by-Step Greenfield Bootstrap (Standard User PowerShell 5.1)

Run Steps 1–6 in a **non-elevated (`IsAdmin = False`) Windows PowerShell 5.1** session as `BERA\r4ind`.

#### Step 1 — Unblock User PowerShell Scripts & Install Missing CLI Prerequisites (`winget`)

```powershell
$ErrorActionPreference = "Stop"

# Fix PowerShell ExecutionPolicy = Undefined (which blocks npm.ps1 and .venv\Scripts\Activate.ps1)
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force

# Install Git, uv (fast Python/wheel manager), and FFmpeg
winget install --id Git.Git       -e --accept-package-agreements --accept-source-agreements
winget install --id astral-sh.uv  -e --accept-package-agreements --accept-source-agreements
winget install --id Gyan.FFmpeg   -e --accept-package-agreements --accept-source-agreements

# Refresh current session PATH without needing a reboot
$env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
            [System.Environment]::GetEnvironmentVariable("Path", "User")

git --version
uv --version
ffmpeg -version | Select-Object -First 1
```

#### Step 2 — Create `E:\Local-AI` Directory Skeleton & Redirect All Caches Off `C:`

```powershell
$ErrorActionPreference = "Stop"

$dirs = @(
    "E:\Local-AI\cache\comfy_temp",
    "E:\Local-AI\cache\huggingface",
    "E:\Local-AI\cache\npm",
    "E:\Local-AI\cache\pip",
    "E:\Local-AI\cache\tmp",
    "E:\Local-AI\cache\torch",
    "E:\Local-AI\cache\uv",
    "E:\Local-AI\config",
    "E:\Local-AI\data\certs",
    "E:\Local-AI\data\db\backups",
    "E:\Local-AI\data\inputs",
    "E:\Local-AI\data\logs",
    "E:\Local-AI\data\outputs",
    "E:\Local-AI\data\quarantine",
    "E:\Local-AI\data\thumbs",
    "E:\Local-AI\models\checkpoints",
    "E:\Local-AI\models\clip",
    "E:\Local-AI\models\loras",
    "E:\Local-AI\models\unet",
    "E:\Local-AI\models\vae",
    "E:\Local-AI\runtimes\python",
    "E:\Local-AI\scripts",
    "E:\Local-AI\workflows"
)
foreach ($d in $dirs) {
    New-Item -ItemType Directory -Force -Path $d | Out-Null
}

# Persist user-level cache redirection off C:\ (132.36 GiB free -> protect OS SSD)
$envMap = @{
    "UV_CACHE_DIR"            = "E:\Local-AI\cache\uv"
    "UV_PYTHON_INSTALL_DIR"   = "E:\Local-AI\runtimes\python"
    "PIP_CACHE_DIR"           = "E:\Local-AI\cache\pip"
    "HF_HOME"                 = "E:\Local-AI\cache\huggingface"
    "TORCH_HOME"              = "E:\Local-AI\cache\torch"
    "NPM_CONFIG_CACHE"        = "E:\Local-AI\cache\npm"
    "HF_HUB_DISABLE_TELEMETRY"= "1"
    "DO_NOT_TRACK"            = "1"
}
foreach ($kv in $envMap.GetEnumerator()) {
    [System.Environment]::SetEnvironmentVariable($kv.Key, $kv.Value, "User")
    Set-Item -Path "Env:\$($kv.Key)" -Value $kv.Value
}
$env:TEMP = "E:\Local-AI\cache\tmp"
$env:TMP  = "E:\Local-AI\cache\tmp"
```

#### Step 3 — Provision Isolated Python `3.12` & Clone Pinned ComfyUI Release

> [!IMPORTANT]
> **Zero Custom Nodes in Phase 1 MVP:** Do **not** install `ComfyUI-Manager` or unreviewed third-party custom nodes. Every approved Phase 1 workflow (`SDXL`, `SDXL-Lightning`, `FLUX.1 [schnell] FP8`) runs on ComfyUI's built-in core nodes, eliminating third-party supply-chain code execution and telemetry leaks.

```powershell
$ErrorActionPreference = "Stop"

# Install standalone CPython 3.12 onto E:\Local-AI\runtimes\python
uv python install 3.12

# Clone ComfyUI and checkout a pinned release tag (never track unpinned floating master in production)
$comfyDir = "E:\Local-AI\runtimes\comfyui"
$pinnedTag = "v0.3.27"   # Update only through explicit tested change-control

if (-not (Test-Path "$comfyDir\.git")) {
    git clone https://github.com/Comfy-Org/ComfyUI.git $comfyDir
}
Push-Location $comfyDir
git fetch --tags --force
git checkout "tags/$pinnedTag"
$commitSha = (git rev-parse HEAD).Trim()
Write-Host "Pinned ComfyUI to tag $pinnedTag (SHA: $commitSha)" -ForegroundColor Green
Pop-Location
```

#### Step 4 — Install Blackwell (`sm_120`) PyTorch 2.7+ (`cu128`) & ComfyUI Dependencies (Protected Against CPU Wheel Overwrite)

> [!WARNING]
> **Preventing `uv` CPU-Wheel Downgrade Trap:** ComfyUI's `requirements.txt` lists unpinned `torch`, `torchvision`, and `torchaudio`. Running a plain `uv pip install -r requirements.txt` against default PyPI after installing `+cu128` wheels risks `uv` replacing the CUDA 12.8 Blackwell wheels with CPU-only PyPI wheels! Always pin the installed `+cu128` versions in a constraints file, filter `torch*` out of `requirements.txt`, and pass `--extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match`.

```powershell
$ErrorActionPreference = "Stop"
$comfyDir = "E:\Local-AI\runtimes\comfyui"
$comfyPy  = "$comfyDir\.venv\Scripts\python.exe"

# Create isolated Python 3.12 venv inside E:\Local-AI\runtimes\comfyui\.venv
uv venv "$comfyDir\.venv" --python 3.12

# 1. Install PyTorch 2.7+ compiled with CUDA 12.8+ (sm_120 Blackwell kernels) FIRST
uv pip install `
    --python $comfyPy `
    --index-url "https://download.pytorch.org/whl/cu128" `
    "torch>=2.7.0" "torchvision>=0.22.0" "torchaudio>=2.7.0"

# 2. Freeze exact +cu128 package versions into a hard constraints file & strip unpinned torch* lines
$constraintsPath = "$comfyDir\.venv\cu128_constraints.txt"
$filteredReqPath = "E:\Local-AI\cache\tmp\comfy_requirements_no_torch.txt"

& $comfyPy -c @"
import importlib.metadata as md, pathlib
lines = [f'{pkg}=={md.version(pkg)}' for pkg in ('torch', 'torchvision', 'torchaudio')]
pathlib.Path(r'$constraintsPath').write_text('\n'.join(lines) + '\n', encoding='utf-8')
print('Pinned cu128 constraints:', lines)
"@

Get-Content "$comfyDir\requirements.txt" | Where-Object {
    $_ -notmatch '^\s*torch(vision|audio|sde)?(\s|$|[<>=!~])'
} | Set-Content -Path $filteredReqPath -Encoding UTF8

# Install torchsde + remaining ComfyUI dependencies while keeping cu128 index & constraints enforced
uv pip install `
    --python $comfyPy `
    --extra-index-url "https://download.pytorch.org/whl/cu128" `
    --index-strategy unsafe-best-match `
    -c $constraintsPath `
    -r $filteredReqPath `
    "torchsde"

# 3. Immediate post-requirements assertion: verify +cu128 wheel was NOT overwritten by CPU PyPI
& $comfyPy -c "import torch; assert torch.version.cuda is not None, 'FATAL: CPU torch wheel installed!'; assert 'sm_120' in torch.cuda.get_arch_list() or 'compute_120' in torch.cuda.get_arch_list(), f'FATAL: sm_120 missing: {torch.cuda.get_arch_list()}'; print('Verified cu128 wheel intact:', torch.__version__)"
```

#### Step 5 — Configure Centralized Model Paths (`extra_model_paths.yaml`)

Write `E:\Local-AI\runtimes\comfyui\extra_model_paths.yaml` so ComfyUI loads checkpoints from `E:\Local-AI\models` without duplicating weights inside `runtimes\comfyui\models`:

```powershell
@"
free_ai_studio:
    base_path: E:/Local-AI/models
    is_default: true
    checkpoints: checkpoints
    diffusion_models: unet
    unet: unet
    vae: vae
    text_encoders: clip
    clip: clip
    loras: loras
"@ | Set-Content -Path "E:\Local-AI\runtimes\comfyui\extra_model_paths.yaml" -Encoding UTF8
```

#### Step 6 — Mandatory RTX 5070 Blackwell (`sm_120`) CUDA Smoke Verification

Before launching ComfyUI, execute this verification command to prove `sm_120` kernels execute natively on `cuda:0` without PTX JIT failures:

```powershell
& "E:\Local-AI\runtimes\comfyui\.venv\Scripts\python.exe" -c @"
import torch
assert torch.cuda.is_available(), 'FATAL: torch.cuda.is_available() is False!'
name = torch.cuda.get_device_name(0)
cap  = torch.cuda.get_device_capability(0)
archs = torch.cuda.get_arch_list()
free_b, total_b = torch.cuda.mem_get_info(0)
print(f'PyTorch       : {torch.__version__} (CUDA build {torch.version.cuda})')
print(f'GPU 0         : {name} | Compute Capability: {cap}')
print(f'Compiled Archs: {archs}')
print(f'VRAM Free/Tot : {free_b / 1048576:.0f} MiB / {total_b / 1048576:.0f} MiB')
assert cap == (12, 0), f'Expected Blackwell (12, 0), got {cap}'
assert 'sm_120' in archs or 'compute_120' in archs, f'FATAL: PyTorch wheel lacks sm_120 support! Archs={archs}'
# Execute real FP16 & BF16 Tensor Core matmul on RTX 5070
for dtype in (torch.float16, torch.bfloat16):
    a = torch.randn((2048, 2048), device='cuda', dtype=dtype)
    b = torch.randn((2048, 2048), device='cuda', dtype=dtype)
    c = a @ b
torch.cuda.synchronize()
print('PASS: Blackwell sm_120 FP16/BF16 Tensor Core execution verified on RTX 5070.')
"@
```

### 5.3 Hardened Loopback Launch Script (`E:\Local-AI\scripts\start_comfyui_loopback.ps1`)

> [!CAUTION]
> **Critical ComfyUI CLI Traps ([original_plan.md](file:///e:/Local-AI/docs/original_plan.md) §4.2 / R-04):**
> 1. **NEVER pass bare `--listen`** without `127.0.0.1` right after it! In ComfyUI's `cli_args.py`, `--listen` with no argument defaults to `0.0.0.0,::` (all IPv4 and IPv6 interfaces), exposing unauthenticated `/prompt`, `/view`, and `/history` to Wi-Fi!
> 2. **NEVER pass `--enable-cors-header *`**! Any malicious webpage visited by a browser on `BERA` could otherwise cross-origin `fetch("http://127.0.0.1:8188/prompt")` and hijack the local GPU.

Save **`E:\Local-AI\scripts\start_comfyui_loopback.ps1`**:

```powershell
$ErrorActionPreference = "Stop"

# 1. Refuse Administrator execution
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if ($isAdmin) {
    throw "SECURITY BLOCK: Run start_comfyui_loopback.ps1 as standard user BERA\r4ind (IsAdmin=False), NOT Administrator."
}

# 2. Enforce E:\Local-AI cache isolation (protect C:\ 132.36 GiB free space)
$env:HF_HOME                 = "E:\Local-AI\cache\huggingface"
$env:TORCH_HOME              = "E:\Local-AI\cache\torch"
$env:UV_CACHE_DIR            = "E:\Local-AI\cache\uv"
$env:PIP_CACHE_DIR           = "E:\Local-AI\cache\pip"
$env:TEMP                    = "E:\Local-AI\cache\tmp"
$env:TMP                     = "E:\Local-AI\cache\tmp"
$env:HF_HUB_DISABLE_TELEMETRY= "1"
$env:DO_NOT_TRACK            = "1"
$env:PYTHONUTF8              = "1"

# 3. Clean stale ephemeral ComfyUI staging files on fresh boot
Remove-Item -Path "E:\Local-AI\cache\comfy_temp\*" -Recurse -Force -ErrorAction SilentlyContinue

# 4. Launch ComfyUI strictly on IPv4 loopback 127.0.0.1:8188
Set-Location "E:\Local-AI\runtimes\comfyui"
& "E:\Local-AI\runtimes\comfyui\.venv\Scripts\python.exe" -s main.py `
    --listen 127.0.0.1 `
    --port 8188 `
    --disable-auto-launch `
    --normalvram `
    --temp-directory "E:\Local-AI\cache\comfy_temp"
```

In a second PowerShell window on `BERA`, verify socket binding immediately after startup:

```powershell
Get-NetTCPConnection -LocalPort 8188 -State Listen | Select-Object LocalAddress, LocalPort, OwningProcess
```

`LocalAddress` **must** equal **`127.0.0.1`** (never `0.0.0.0` or `::`).

### 5.4 Worker <-> ComfyUI Operational Rules (Neon Review #2, #9, #10, #11, #14)

Operators managing or debugging `BERA` must respect five invariants linking the Studio backend worker to ComfyUI:

1. **Ephemeral Staging & `/history` Purge (Finding #2)**:
   - User uploads are decoded, EXIF-stripped, re-encoded, and stored under `E:\Local-AI\data\inputs\<input_uuid>.png`.
   - When executing a job, the worker patches the approved JSON dict in memory (setting `SaveImage.inputs.filename_prefix = "studio_job_<job_id>"`, never raw string interpolation), stages any required input to `runtimes\comfyui\input\studio_in_<job_id>.png`, awaits completion, ingests each generated artifact into `E:\Local-AI\data\outputs\<output_uuid>.png` with a compressed WebP gallery thumbnail at `E:\Local-AI\data\thumbs\<output_uuid>.webp`, **immediately deletes** `runtimes\comfyui\input\studio_in_<job_id>*` and `runtimes\comfyui\output\studio_job_<job_id>*`, and sends `POST http://127.0.0.1:8188/history` with `{"delete": ["<comfy_prompt_id>"]}`.
   - Result: `runtimes\comfyui\input\` and `runtimes\comfyui\output\` remain **empty at rest**, guaranteeing user *"Delete my job"* and 24–48h TTL retention leave zero shadow copies inside ComfyUI.
2. **Never Call `http://127.0.0.1:8188/interrupt` Manually (Finding #9)**:
   - Always cancel jobs via the Studio UI or Admin panel (`POST /api/jobs/{id}/cancel`). The worker checks `GET /queue` first and issues `/interrupt` **only** if `queue_running` still matches the target job's `comfy_prompt_id`, preventing race conditions that kill the next user's job.
3. **Crash / Restart Reconciliation & Online SQLite Backups (Findings #10 & #14)**:
   - `E:\Local-AI\data\db\studio.sqlite3` runs in `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;`.
   - **Never back up `studio.sqlite3` by raw `Copy-Item` while the server is running** (copying `.sqlite3` without matching `.sqlite3-wal` frames corrupts the snapshot). Always run the online SQLite backup helper into `E:\Local-AI\data\db\backups\`:
     ```powershell
     $ts = Get-Date -Format "yyyyMMdd_HHmmss"
     & "E:\Local-AI\.venv\Scripts\python.exe" -c "import sqlite3; src=sqlite3.connect(r'E:\Local-AI\data\db\studio.sqlite3'); dst=sqlite3.connect(r'E:\Local-AI\data\db\backups\studio_$ts.sqlite3'); src.backup(dst); dst.close(); src.close(); print('Backup complete:', r'E:\Local-AI\data\db\backups\studio_$ts.sqlite3')"
     ```
4. **Cold-Install Validation via `MockInferenceBackend` (Finding #11)**:
   - Before downloading `6–16 GiB` model checkpoints, operators can start Free AI Studio with `INFERENCE_BACKEND=mock` in `E:\Local-AI\.env` to verify end-to-end LAN HTTPS, mobile Root CA trust, CSRF/Origin rejections, SQLite queue concurrency, cancellation, and Windows file-lock-tolerant retention cleanup without starting ComfyUI.
5. **Redacted Rotating Logs (Finding #14)**:
   - Inspect operational health in **`E:\Local-AI\data\logs\api.log`** and **`E:\Local-AI\data\logs\worker.log`** (`RotatingFileHandler`, e.g., `10 MiB x 5` files). Logs record `job_id`, `model_id`, queue/inference latency, peak NVML VRAM, and disk free space — **never** raw user prompts, session cookies, CSRF tokens, or private image paths.

---

## 6. 10.0 GiB Usable VRAM Model Strategy, Checksum Manifest & Release Gate Checklist

### 6.1 Phase 1 Candidate Models & License Governance (`<= 9,500 MiB` VRAM Budget Ceiling)

With **`10,246 MiB` (`10.01 GiB`)** free VRAM on `BERA` at a `2560x1440` idle desktop, SQLite schema constraints enforce **`min_free_vram_mib <= 9,500 MiB`** (`<= 9.28 GiB`) on every registered model (`<= 11,500 MiB` total GPU `memory.used`), preserving **`>= 746 MiB`** free VRAM headroom for Windows 11 DWM spikes.

| Candidate ID | Model / Weight Files (`E:\Local-AI\models\...`) | Disk Size | Precision & ComfyUI Memory Profile (`1024x1024`, Batch 1) | Measured / Expected Peak VRAM & Host RAM | License & Allowed Scope | Phase 1 Verdict |
| :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| **`sdxl-base-1.0`** *(Primary Default)* | `checkpoints\sd_xl_base_1.0.safetensors` + `vae\sdxl_vae_fp16fix.safetensors` | `~6.78 GiB` | Native **FP16** (`25–30` steps, Euler / DPM++ 2M Karras); fits 100% in VRAM without CPU layer streaming | **`~7.2–8.1 GiB` VRAM** (`min_free_vram_mib: 8500`); `+2.5 GiB` RAM | **CreativeML OpenRAIL++-M** — Commercial & private LAN hosting permitted **if** OpenRAIL++-M acceptable-use restrictions are enforced & linked in UI notice. | **RECOMMENDED BASELINE** (safest thermal/VRAM margin on `BERA`). |
| **`sdxl-lightning-4step`** *(Fast Preset)* | Above SDXL Base + `loras\sdxl_lightning_4step_lora.safetensors` | `+0.39 GiB` (`~7.17 GiB`) | Native **FP16** (`4` or `8` steps, `cfg=1.0`, Euler + `sgm_uniform`) | **`~7.3–8.2 GiB` VRAM** (`min_free_vram_mib: 8500`); `+2.7 GiB` RAM | LoRA weights: **Apache-2.0** (ByteDance); Base weights: **CreativeML OpenRAIL++-M** (composite deployment inherits OpenRAIL++-M use restrictions). | **RECOMMENDED FAST PRESET** (sub-3s warm generation on RTX 5070). |
| **`flux1-schnell-fp8`** *(High-Adherence)* | `unet\flux1-schnell-fp8-e4m3fn.safetensors` (`~11.1 GiB`) + `clip\t5xxl_fp8_e4m3fn.safetensors` (`~4.6 GiB`) + `clip\clip_l.safetensors` (`~0.23 GiB`) + `vae\ae.safetensors` (`~0.32 GiB`) *(or merged Comfy-Org `flux1-schnell-fp8.safetensors` ~16.1 GiB)* | `~16.1 GiB` | **FP8 (`e4m3fn`)** (`4` steps) + ComfyUI `--normalvram` sequential stage streaming over **PCIe Gen 5 x16** (runs T5-XXL FP8 -> offloads T5 to DDR5 -> runs Flux UNet FP8 -> decodes `ae` VAE) | **`~8.8–9.2 GiB` VRAM** (**`min_free_vram_mib: 9400`**, within `<= 9,500 MiB` cap); **`+9.5–11.5 GiB` Host RAM** (near the `10–12 GiB` RAM ceiling!) | **Apache-2.0** (Black Forest Labs) — Clean permissive open-source license; **commercial & household hosting permitted**. | **CANDIDATE (Gate Required)** — Enable **only** if the 20-job benchmark passes `<= 9,500 MiB` workflow VRAM and zero RAM swap thrashing. |
| **`flux1-dev-fp8`** *(Restricted)* | `flux1-dev-fp8.safetensors` (`20` steps, guidance `3.5`) | `~16.1 GiB` | Same **FP8 + `--normalvram`** PCIe Gen 5 streaming profile as `schnell-fp8`, 5x longer GPU hold time per job | **`~8.9–9.3 GiB` VRAM** (**`min_free_vram_mib: 9400`**); `+10–12 GiB` Host RAM | **FLUX.1 [dev] Non-Commercial License** — **Strictly prohibits commercial services / revenue-generating hosting** without a paid BFL commercial license. | **KEEP DISABLED BY DEFAULT** (`commercial_allowed: false`; personal non-commercial testing only). |

> [!WARNING]
> **Full-Precision BF16/FP16 Flux & Video Checkpoints Are Blocked on `BERA`:** Unquantized `flux1-dev.safetensors` (`~23.8 GB` UNet alone) exceeds both `10.01 GiB` free VRAM and `16.20 GiB` free physical DDR5 RAM, causing severe SSD pagefile thrashing and WDDM driver hangs. Phase 2 (Image Editing / `"img2img"`) and Phase 3 (Short Video / `"video"`) remain **feature-flagged OFF** until Phase 1 (`"txt2img"`) is stable and dedicated quantized benchmarks pass.

### 6.2 Multi-Artifact Checksum & License Registry (`E:\Local-AI\workflows\models_manifest.json`)

Every required weight file placed under `E:\Local-AI\models\` (`checkpoint`, `vae`, `lora`, `unet`, `clip`) **must** be hashed via SHA-256 and listed in that model's `artifacts` array inside `E:\Local-AI\workflows\models_manifest.json` before `enabled` is set to `true` ([original_plan.md](file:///e:/Local-AI/docs/original_plan.md) §6.2; [plan_review_neon.md](file:///e:/Local-AI/docs/plan_review_neon.md) #11). On worker startup (and whenever an admin syncs or enables a model), the backend syncs `artifacts` into SQLite `model_artifacts` and verifies every file's `expected_sha256` (64-char hex) and `size_bytes`; any missing or mismatched artifact marks the model **`UNHEALTHY_CHECKSUM_MISMATCH`** and blocks job submission.

#### Computing Exact `expected_sha256` & `size_bytes` on `BERA` (PowerShell 5.1)

```powershell
Get-ChildItem -Path "E:\Local-AI\models" -Recurse -File | ForEach-Object {
    $hash = (Get-FileHash -Path $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    [PSCustomObject]@{
        relpath         = $_.FullName.Substring("E:\Local-AI\models\".Length).Replace("\", "/")
        size_bytes      = $_.Length
        expected_sha256 = $hash
    }
} | Format-Table -AutoSize
```

#### Reference `E:\Local-AI\workflows\models_manifest.json` Schema

```json
{
  "schema_version": 1,
  "host": "BERA",
  "gpu_usable_vram_ceiling_mib": 10246,
  "max_allowed_min_free_vram_mib": 9500,
  "models": [
    {
      "model_id": "sdxl-base-1.0",
      "display_name": "SDXL 1.0 (Balanced FP16)",
      "phase": 1,
      "task_type": "txt2img",
      "enabled": false,
      "workflow_path": "workflows/sdxl_txt2img_base.json",
      "workflow_spec_path": "workflows/sdxl_txt2img_base.spec.json",
      "min_free_vram_mib": 8500,
      "expected_peak_vram_mib": 8300,
      "expected_peak_host_ram_mib": 3200,
      "allowed_resolutions": ["1024x1024", "832x1216", "1216x832"],
      "default_steps": 25,
      "max_steps": 35,
      "job_timeout_seconds": 90,
      "license": {
        "weights_spdx_or_name": "CreativeML-OpenRAIL++-M",
        "commercial_allowed": true,
        "redistribution_allowed": true,
        "attribution_required": true,
        "use_restrictions_url": "https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/blob/main/LICENSE.md"
      },
      "artifacts": [
        {
          "role": "checkpoint",
          "relpath": "checkpoints/sd_xl_base_1.0.safetensors",
          "expected_sha256": "31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b",
          "size_bytes": 6938078334,
          "license": "CreativeML-OpenRAIL++-M",
          "source_url": "https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/462165984030d82259a11f4367a4eed129e94a7b/sd_xl_base_1.0.safetensors",
          "revision": "462165984030d82259a11f4367a4eed129e94a7b",
          "downloaded_at": "2026-12-24"
        },
        {
          "role": "vae",
          "relpath": "vae/sdxl_vae_fp16fix.safetensors",
          "expected_sha256": "235745af8d86bf4a4c1b5b8f5cf3937e80a92b0c6882bf42f36d6a6c3a9f3e7b",
          "size_bytes": 334641164,
          "license": "CreativeML-OpenRAIL++-M",
          "source_url": "https://huggingface.co/madebyollin/sdxl-vae-fp16-fix/resolve/207b9fafbb66ff37a8fe13a5a8c604eb5f0ef76a/sdxl_vae.safetensors",
          "revision": "207b9fafbb66ff37a8fe13a5a8c604eb5f0ef76a",
          "downloaded_at": "2026-12-24"
        }
      ],
      "rollback_model_id": null
    }
  ]
}
```
*(Always replace `size_bytes` and `expected_sha256` with the exact output of `Get-FileHash` on each downloaded artifact and cross-check against the pinned Hugging Face commit LFS pointer before setting `"enabled": true`.)*

### 6.3 20-Job Cold/Warm Benchmark & 1440p Gaming Mode Protocol

No model or workflow may be enabled for household Wi-Fi users until it passes all three benchmark runs below on `BERA` ([original_plan.md](file:///e:/Local-AI/docs/original_plan.md) §11).

#### Step 1 — Start Continuous 1-Second GPU Telemetry Capture on `BERA`

Open a background PowerShell window before starting the 20-job suite:

```powershell
$csvPath = "E:\Local-AI\data\logs\benchmark_gpu_$(Get-Date -Format 'yyyyMMdd_HHmmss').csv"
nvidia-smi --query-gpu=timestamp,pstate,temperature.gpu,power.draw,utilization.gpu,memory.used,memory.free `
    --format=csv -l 1 | Tee-Object -FilePath $csvPath
```

#### Step 2 — Run Set A: 20-Job Cold + Warm Benchmark (Idle `2560x1440` Desktop)

1. Close games and heavy video editors so `nvidia-smi` shows baseline **`memory.free >= 10,000 MiB`** (`~1,700 MiB` desktop usage).
2. Restart `start_comfyui_loopback.ps1` cleanly so VRAM model cache is completely cold.
3. Submit **20 consecutive jobs** through the Free AI Studio API (`1` cold-start job `#1` + `19` warm-start jobs `#2–#20`), rotating across all three approved aspect ratios (`1024x1024`, `832x1216`, `1216x832`) at the workflow's default and max step counts.
4. Record:
   - Cold-start total wall time (Job `#1`, includes NVMe -> PCIe Gen 5 -> GDDR7 checkpoint load).
   - Warm-start **median (p50)** and **p95** wall time across Jobs `#2–#20` *(use these measured numbers—never guesses—to populate the UI estimated wait range)*.
   - Peak GPU `memory.used` / minimum `memory.free` from `$csvPath`.
   - Peak Windows physical memory load (`(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory`).
   - Peak GPU core temperature (`temperature.gpu`) and total `E:` disk writes.

#### Step 3 — Run Set B: Owner 1440p Gaming Mode & NVML Free-VRAM Guard Verification

Because the RTX 5070 drives `BERA`'s `2560x1440` display directly (no iGPU on `i5-13400F`), a modern 1440p game typically consumes **`5–9 GiB` VRAM**, leaving only `1–5 GiB` free — guaranteeing CUDA OOM or game stutter if ComfyUI attempts an `8–9.5 GiB` job concurrently.

**Mandatory Policy (`BERA` Gaming Mode & Low-VRAM Deferral — Neon Review #12):** Free AI Studio **pauses GPU inference during 1440p gaming** via dual protection synchronized through SQLite `system_state`:
1. **Manual Admin Gaming Mode Toggle (`POST /api/admin/gaming-mode`)**: Clicking *Enable Gaming Mode* in the Admin dashboard sets `system_state.gaming_mode_enabled = 1` in SQLite (the API never calls ComfyUI directly). Once any currently running job finishes, **the Worker** observes `gaming_mode_enabled = 1` and issues `POST http://127.0.0.1:8188/free` (`{"unload_models": true, "free_memory": true}`), releasing `~6.5–9 GiB` of cached weights back to Windows for gaming while continuing to accept new LAN submissions safely into `QUEUED`.
2. **Automatic NVML Pre-Flight Low-VRAM Deferral**: Even if the owner launches a 1440p game without toggling Gaming Mode, before claiming any `QUEUED` job the worker queries `pynvml` (`nvidia-ml-py`, fallback `nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits` executed with `creationflags=subprocess.CREATE_NO_WINDOW`). If `free_vram_mib < model.min_free_vram_mib` (and ComfyUI is not already holding that model cached), the worker sets **`system_state.vram_deferred = 1`** and **`system_state.vram_deferred_reason = 'GPU_BUSY_EXTERNAL_APP'`**, leaves jobs safely in `QUEUED`, re-checks NVML free VRAM every **`30 s`**, and automatically clears `vram_deferred = 0` (`vram_deferred_reason = NULL`) to resume claiming jobs once the game closes and free VRAM recovers above `min_free_vram_mib`.

**Test Verification**: Launch a 1440p game on `BERA` consuming `> 4 GiB` VRAM (`memory.free < 6,500 MiB`), submit a job from a phone on `ChowChow_5Ghz`, and verify `system_state.vram_deferred = 1` (`vram_deferred_reason = 'GPU_BUSY_EXTERNAL_APP'`) holds the job safely `QUEUED` with **zero game frame-drops or CUDA OOM errors**, then auto-resumes within `30 s` after exiting the game.

#### Step 4 — Run Set C: Multi-Client Wi-Fi Contention Test (`3–5` Concurrent Devices)

Connect `3–5` household devices (phones/tablets/laptops across `ChowChow_5Ghz` and `2.4 GHz`), queue `4` jobs simultaneously while `1` GPU job is actively running, and verify:
- `GET /api/jobs` and gallery WebP thumbnail requests respond in **`< 300 ms` p95**.
- SQLite `WAL` + `BEGIN IMMEDIATE` prevents any `database is locked` (`500`) errors.
- Session A receives `404 Not Found` if it probes Session B's `job_id` or artifact download URL.

#### Phase 1 Benchmark Pass / Fail Gate Thresholds

| Metric | Mandatory Pass Threshold on `BERA` |
| :--- | :--- |
| **Job Completion Reliability** | **`20 / 20` (`0%` failure rate)** — zero CUDA OOM, zero WDDM TDR driver resets, zero orphaned files in `runtimes\comfyui\output\`. |
| **Peak GPU VRAM Used** | **`<= 11,500 MiB` total `memory.used`** (`<= 9,500 MiB` workflow ceiling; `>= 727 MiB` `memory.free` floor remaining out of `12,227 MiB`). |
| **Peak Host Physical RAM** | **`<= 28.0 GiB` total used** (`>= 3.8 GiB` free physical RAM remaining out of `31.83 GiB`; zero SSD swap thrashing). |
| **Peak GPU Temperature** | **`<= 80 °C`** sustained (`< 83 °C` RTX 5070 thermal throttle point). |
| **Gaming Coexistence** | **Zero OOM crashes** when free VRAM `< min_free_vram_mib`; `/free` unloads ComfyUI weights within `< 3 s` on Gaming Mode activation. |

---

### 6.4 Master Release Gate

#### A. Technical Pre-Invite Release Blockers (Must Be `100%` Checked Before Inviting Household Wi-Fi Users)

- [ ] **Network & DHCP**: `BERA` Wi-Fi MAC randomization is **Off** (`70-1A-B8-E5-29-87`); router `192.168.1.1` reserves `192.168.1.192`; zero router port-forwards, DMZ, or UPnP rules exist; mobile-data negative test (`T-NET-05`) times out.
- [ ] **Firewall & Loopback Isolation**: `setup_admin_once.ps1` executed; TCP `8443` allowed **only** on `Private` profile from `192.168.1.0/24`; `Get-NetTCPConnection -LocalPort 8188` shows `127.0.0.1` only; phone test (`T-NET-04`) confirms `192.168.1.192:8188` and `:8000` are unreachable.
- [ ] **Trusted Local HTTPS**: ECDSA P-256 `root_ca.cer` installed and verified on `BERA` and target iOS/Android/Windows devices; `https://192.168.1.192:8443` opens with **zero certificate warnings** and `__Host-studio_session` (`Secure; HttpOnly; SameSite=Lax`) session cookies.
- [ ] **App Security Controls**: Invite-code / PIN login enabled (separate strong Admin password with step-up re-auth and loopback recovery); canonical `Host` allowlist (`192.168.1.192:8443`, `127.0.0.1:8443`, `[::1]:8443`, `localhost:8443`, `bera:8443`, `bera.local:8443`, `ai-studio.home.arpa:8443`), `Origin`/`Referer` verification, and `X-CSRF-Token` active on all mutating endpoints.
- [ ] **Storage, Power & Process Hygiene**: Daily services run with `IsAdmin = False`; AC Sleep confirmed `0x00000000` (`Never`) + worker `WakeLockThread` active; all caches redirected to `E:\Local-AI\cache`; `E:` watermarks active (`186.30 GiB` soft / `139.73 GiB` hard stop / `149.04 GiB` recovery); `runtimes\comfyui\input` (`studio_in_<job_id>*`) & `output` (`studio_job_<job_id>*`) + `/history` purged after every job.
- [ ] **Model & Benchmark Gate**: Approved Phase 1 (`"txt2img"`) model passes multi-artifact SHA-256 verification (`model_artifacts` synced from `workflows\models_manifest.json`), `min_free_vram_mib <= 9500`, license check, and the 20-job cold/warm + Gaming Mode (`vram_deferred = 1` / `/free`) benchmark above. Phase 2 (`"img2img"`) and Phase 3 (`"video"`) remain disabled.


