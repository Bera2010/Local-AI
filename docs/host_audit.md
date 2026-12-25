# Host Hardware & Environment Audit — Free AI Studio (`E:\Local-AI`)

- **Audit Timestamp**: `2026-12-24 21:41–21:43` (Updated & Re-verified `2026-12-24 22:00` post-upgrade, UTC+7)
- **Host / User**: `BERA` (`BERA\r4ind`)
- **Workspace**: `E:\Local-AI`
- **Methodology**: Read-only Windows PowerShell 5.1 queries (`CIM/WMI`, `Storage`, `NetAdapter`/`NetTCPIP`, `nvidia-smi`, `netsh wlan`, `powercfg`, Registry, and shallow filesystem checks). No host settings or files outside this report were modified.

---

## 1. Executive Comparison: `plan.md` Assumptions vs. Measured Host

| Dimension | `plan.md` Assumption | Actual Measured Host | Impact / Action Needed |
| :--- | :--- | :--- | :--- |
| **OS & Edition** | Windows PC (exact version open in Sec. 13) | **Windows 11 Pro 26H2** (`EditionID: Professional`, 64-bit, Build `10.0.26300`), non-elevated shell (`IsAdmin=False`) | Native Windows processes remain optimal for VRAM efficiency; Windows 11 Pro additionally unlocks `lusrmgr.msc` (dedicated least-privilege local worker account), `gpedit.msc`, and BitLocker. One-time `UAC` elevation needed for firewall & local CA trust. |
| **CPU** | Intel Core i5-13400F | **13th Gen Intel Core i5-13400F** (10C / 16T, 2.50 GHz base, 20 MiB L3) on **ASRock B760M Steel Legend WiFi** | **Matches assumption.** Note: `-F` SKU has **no iGPU**; Windows 11 desktop + display output (`2560x1440`) runs on the RTX 5070 and permanently consumes ~1.7 GiB VRAM. |
| **System RAM** | 32 GB DDR5 | **32 GiB DDR5-4800** (`2 x 16 GiB` Kingston `KF548C38-16`, Dual-Channel); **31.83 GiB** OS-visible, **~16.20 GiB free** at baseline | **Matches assumption.** Because OS + desktop apps already use ~15.6 GiB, ComfyUI CPU weight offloading / pinned-memory cache must stay within a **10–12 GiB ceiling** to avoid Windows pagefile thrashing. |
| **GPU & VRAM** | NVIDIA RTX 5070, 12 GB GDDR7 | **NVIDIA GeForce RTX 5070** (`12,227 MiB` total, Blackwell Compute Cap `12.0` / `sm_120`, PCIe Gen 5 x16, Driver `610.88`, CUDA `13.3` UMD), **10,246 MiB (~10.01 GiB) free** at idle | **Hardware matches, but usable VRAM is ~10.0 GiB (not 12.0 GiB)** due to `1,698 MiB` WDDM/1440p desktop usage + `283 MiB` WDDM reservation. Requires Blackwell-compatible PyTorch wheels (`sm_120`, CUDA 12.8+/13.x) and VRAM budgets capped at **<= 9.5–10.0 GiB**. |
| **Storage Layout** | 500 GB NVMe + 500 GB NVMe (1.0 TB total) | **3 Healthy SSDs (1.75 TB physical / 1,628.39 GiB formatted)**:<br>• `C:` **464.00 GiB** NVMe (`132.36 GiB` / `28.53%` free)<br>• `D:` **232.88 GiB** SATA SSD (`104.73 GiB` / `44.97%` free)<br>• `E:` **931.51 GiB** NVMe (`804.94 GiB` / `86.41%` free) | **Significantly better than assumed on `E:`** (1 TB NVMe with **804.94 GiB free**, >2x expected AI space). However, `C:` only has `132.36 GiB` free — **must redirect all caches** (`HF_HOME`, `TORCH_HOME`, `UV_CACHE_DIR`, `PIP_CACHE_DIR`, worker `TEMP`) onto `E:\Local-AI`. |
| **Network & Wi-Fi** | Wi-Fi on trusted home LAN (adapter, profile, IP open in Sec. 13) | **Intel Wi-Fi 6E AX211 160MHz** on SSID `ChowChow_5Ghz` (`802.11ax`, `5 GHz` Ch `153`, Signal `80%` / `-65 dBm`, RX `576 Mbps` / TX `360 Mbps`), Profile **`Private`**, DHCP IP **`192.168.1.192/24`** | **Ready for LAN hosting.** Windows profile is already **`Private`**. Set a **router DHCP reservation** (`70-1A-B8-E5-29-87` -> `192.168.1.192`) so LAN URLs and TLS certificates do not break on lease renewal. Motherboard also has an unused **Realtek 2.5GbE** port if wired Ethernet is ever desired. |
| **TCP Ports** | Need ports for proxy, UI, API, ComfyUI | Ports `80, 443, 3000, 5173, 8000, 8080, 8188, 11434` all have **0 active listeners** | **No port conflicts.** Standard ports (`443`/`8443`, `3000`/`5173`, `8000`, `8188`) are completely free. |
| **Power & Sleep** | Home desktop serving LAN clients | Active plan: **`Balanced`**; **AC Sleep = Disabled (`0 s` / Never, `0x00000000`)**, Hibernate = `Never`, Disk Idle = `20 min` | **Resolved (verified live).** AC sleep is now disabled (`0x00000000`). Keep worker `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` while jobs are queued/running as defense-in-depth against future power-plan resets. |
| **Runtimes & Tools** | Python, Node, Git, reverse proxy / TLS tooling | **Present**: Python `3.15.1` (`C:\Python315`), Node `v24.22.1`, npm `11.19.1` (`npm.ps1` blocked by PS ExecutionPolicy), `winget`, `choco`<br>**Missing**: `git`, `uv`, `pnpm`, `ffmpeg`, `caddy`, `mkcert`, `openssl`, `docker`, `ollama` | **Critical bootstrap actions needed**:<br>1. **Do NOT use Python 3.15 for ComfyUI/PyTorch** (ecosystem wheels target Python **3.12**). Install `uv` and provision isolated **Python 3.12** venvs on `E:\Local-AI`.<br>2. Install **`git`**, **`ffmpeg`**, and **`caddy`** (plus **`mkcert`** if desired) via `winget`.<br>3. Set `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. |
| **Existing AI Stack** | Open in Sec. 13 (ComfyUI installed or greenfield?) | **None installed.** Zero existing ComfyUI, StabilityMatrix, SD-WebUI, Forge, Ollama, or `.safetensors`/`.ckpt`/`.gguf` model libraries found. | **Clean greenfield installation** directly inside `E:\Local-AI`. No legacy migration or shared-folder conflicts. |

---

## 2. Detailed Hardware & Environment Measurements

### 2.1 Operating System, User Context & Shell Policy

| Property | Measured Value |
| :--- | :--- |
| **OS Caption** | `Microsoft Windows 11 Pro` (`EditionID: Professional`, 64-bit — upgraded from Home & verified at `22:00`) |
| **Display Version / Build** | `26H2` — Version `10.0.26300`, Build `26300.10251` |
| **Hostname / User** | `BERA` / `BERA\r4ind` |
| **Current Shell Elevation** | `IsAdmin = False` (Standard User token) |
| **Last Boot Time** | `2026-12-21 20:26:19` |
| **PowerShell Version** | Windows PowerShell `5.1` (`pwsh` / PowerShell 7 not required, scripts must remain PS 5.1-compatible) |
| **PowerShell ExecutionPolicy** | `Undefined` across all 5 scopes (`MachinePolicy`, `UserPolicy`, `Process`, `CurrentUser`, `LocalMachine`) |

**Key Findings**:
- Because all PowerShell execution policy scopes are `Undefined`, Windows defaults to `Restricted`, causing `npm.ps1` (and future `.venv\Scripts\Activate.ps1` scripts) to fail with `PSSecurityException` while `npm.cmd` succeeds. Running `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force` fixes this without requiring Administrator privileges.
- Windows 11 Pro supports full Local Users & Groups (`lusrmgr.msc`), Group Policy (`gpedit.msc`), BitLocker, and Hyper-V/WSL2. Running the Free AI Studio stack natively on Windows (`uv`/Python venvs + Node.js + native TLS/Caddy) remains optimal on a 32 GiB RAM / 12 GB VRAM system because it avoids WSL2/VM memory reservation overhead while letting us isolate the worker under a restricted local Windows account if desired.

---

### 2.2 Motherboard, CPU & Physical Memory

| Component | Measured Specification |
| :--- | :--- |
| **Motherboard** | `ASRock B760M Steel Legend WiFi` (BIOS `14.02`) |
| **CPU Model** | `13th Gen Intel(R) Core(TM) i5-13400F` (`GenuineIntel`, Family 6 Model 191 Stepping 2) |
| **Cores / Threads** | `10` Physical Cores (6 Performance + 4 Efficient) / `16` Logical Processors |
| **Clocks & Cache** | `2500 MHz` Base Clock (up to 4.6 GHz Turbo) / `20,480 KiB` (20 MiB) L3 Cache |
| **Integrated Graphics** | **None** (`-F` SKU) |
| **Physical RAM Installed** | **32 GiB DDR5** (`2 x 16 GiB`, `SMBIOSMemoryType = 34` [DDR5]) |
| **DIMM 1** | `Controller0-ChannelA-DIMM1` (`BANK 0`): Kingston `16 GiB` @ `4800 MT/s` (Configured `4800 MT/s`) |
| **DIMM 2** | `Controller1-ChannelA-DIMM1` (`BANK 0`): Kingston `KF548C38-16` `16 GiB` @ `4800 MT/s` (Configured `4800 MT/s`) |
| **OS-Visible Total RAM** | `33,379,596 KiB` (**31.83 GiB**) |
| **Free Physical RAM (Audit Baseline)** | `16,984,808 KiB` (**16.20 GiB**–**16.33 GiB** free; `~48%` memory load) |

---

### 2.3 GPU, CUDA Driver & Usable VRAM Budget

| Metric | Measured Value (`nvidia-smi` & WMI) |
| :--- | :--- |
| **GPU Model** | `NVIDIA GeForce RTX 5070` (Blackwell architecture) |
| **CUDA Compute Capability** | **`12.0`** (`sm_120`) |
| **PCIe Link** | **PCIe Gen 5 x16** (Current: `Gen 5 x16` / Max: `Gen 5 x16`) |
| **Driver Model & Display** | `WDDM` — Display Active `On` (`2560 x 1440` primary monitor) |
| **NVIDIA Driver Version** | **`610.88`** (WDDM `32.0.16.1088`, Date `2026-07-22`) |
| **CUDA Driver UMD Version** | **`13.3`** (Host `nvcc` toolkit not installed) |
| **Total Physical VRAM** | **`12,227 MiB`** (`11.94 GiB`; Note: WMI `AdapterRAM` clips at 32-bit `4 GiB`) |
| **Baseline Used VRAM (Idle Desktop)** | **`1,696–1,698 MiB`** (`1.66 GiB`) — 0 CUDA compute processes running |
| **WDDM Reserved Overhead** | **`~283 MiB`** (`12227 - 1698 - 10246`) |
| **Actual Free / Allocatable VRAM** | **`10,246 MiB` (`10.01 GiB`)** |
| **Idle Thermal & Power State** | `51 °C`, Fan `0%` (zero-RPM idle), P-State `P0`, `36.73 W` draw / `250.00 W` power limit |
| **Running CUDA Compute Processes** | `None` (`0` processes) |

**Architectural Implications**:
1. **10.0 GiB Practical VRAM Ceiling**: Because the `i5-13400F` has no iGPU, Windows DWM, browsers, and desktop apps allocate `~1.7 GiB` directly on the RTX 5070. All model presets and concurrency rules must assume **~10.0 GiB (`10,246 MiB`) maximum free VRAM** (strict single-GPU execution queue: `concurrency = 1`, FP8/GGUF Q4–Q8 quantization for large Flux/video models, tiled VAE decode, and explicit model unload hooks when switching heavy pipelines).
2. **Blackwell (`sm_120`) + PCIe Gen 5 x16 Advantage**:
   - PyTorch **must** be installed from a wheel index built with Blackwell `sm_120` kernels (CUDA `12.8+` or `13.x`); older CUDA `12.1`/`12.4` PyTorch wheels will fail at runtime with `no kernel image is available for execution on the device`.
   - Full **PCIe Gen 5 x16** (~64 GB/s bidirectional bandwidth) makes CPU<->GPU weight streaming and ComfyUI `--normalvram` / layer-offloading exceptionally fast on this motherboard.

---

### 2.4 Storage Topology, Volume Free Space & `E:` Watermarks

#### Physical Disks (`Get-PhysicalDisk`)

| Disk ID | Friendly Name | Media Type | Bus Type | Health / Status | Physical Capacity |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `1` | `WD_BLACK SN770 500GB` | SSD | **NVMe** | `Healthy` / `OK` | `500.1 GB` (`465.76 GiB`) |
| `0` | `SanDisk SDSSDH3 250G` | SSD | **SATA** | `Healthy` / `OK` | `250.1 GB` (`232.89 GiB`) |
| `2` | `KIOXIA-EXCERIA PLUS G3 SSD` | SSD | **NVMe** | `Healthy` / `OK` | `1000.2 GB` (`931.51 GiB`) |

#### Logical Volumes (`Win32_LogicalDisk` / `.NET DriveInfo`)

| Drive | Volume Label | FS | Total (`GiB`) | Used (`GiB`) | Free (`GiB`) | Free (`%`) | Assigned Role for Free AI Studio |
| :---: | :--- | :---: | ---: | ---: | ---: | ---: | :--- |
| **`C:`** | `WD_BLACK SN770` | NTFS | `464.00` | `331.64` | **`132.36`** | `28.53%` | OS & system binaries only. **Keep AI caches/models off `C:`.** |
| **`D:`** | `SanDisk SDSSDH3` | NTFS | `232.88` | `128.15` | **`104.73`** | `44.97%` | Personal/games SATA SSD. Not needed for active AI runtime. |
| **`E:`** | `KIOXIA-EXCERIA PLUS G3` | NTFS | **`931.51`** | `126.57` | **`804.94`** | **`86.41%`** | **Primary AI Workspace (`E:\Local-AI`)**: runtimes, models, caches, DB, outputs. |

#### Concrete Free-Space Watermarks for `E:` (`931.5125 GiB` / `1,000,203,087,872` bytes)

| Watermark Tier | Policy Threshold | Minimum Free Space Required on `E:` | Max Total `E:` Used | Remaining Net Budget for `E:\Local-AI` (from current `804.94 GiB` free) | Recommended System Behavior |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Soft Warning (20%)** | `20%` of `931.51 GiB` | **`186.30 GiB`** (`~200.04 GB`) | `745.21 GiB` | **`618.64 GiB`** | Surface UI storage banner; trigger automated temp/preview/orphan cache cleanup; warn before downloading new large checkpoints. |
| **Hard Floor (15%)** | `15%` of `931.51 GiB` | **`139.73 GiB`** (`~150.03 GB`) | `791.79 GiB` | **`665.21 GiB`** | Block new model downloads and large batch jobs until outputs/models are pruned; preserves KIOXIA NVMe SLC cache & wear-leveling performance. |

> **Cache Isolation Requirement**: By default, Python, Hugging Face, PyTorch, and `uv`/`pip` write tens of gigabytes into `C:\Users\r4ind\.cache` and `C:\Users\r4ind\AppData\Local`. All launcher scripts for Free AI Studio **must** export:
> - `HF_HOME=E:\Local-AI\cache\huggingface`
> - `TORCH_HOME=E:\Local-AI\cache\torch`
> - `UV_CACHE_DIR=E:\Local-AI\cache\uv`
> - `PIP_CACHE_DIR=E:\Local-AI\cache\pip`
> - `TEMP=E:\Local-AI\cache\tmp` and `TMP=E:\Local-AI\cache\tmp`

---

### 2.5 Network, Wi-Fi & Port Audit

#### Network Interfaces & Active Wi-Fi Telemetry

| Property | Measured Value |
| :--- | :--- |
| **Active Interface (`WiFi`)** | `Intel(R) Wi-Fi 6E AX211 160MHz` (`MAC: 70-1A-B8-E5-29-87`, Status: `Up`) |
| **Standby Wired NIC (`Ethernet`)** | `Realtek Gaming 2.5GbE Family Controller` (`MAC: 9C-6B-00-0B-10-8B`, Status: `Disconnected`) |
| **Connected SSID / BSSID** | `ChowChow_5Ghz` / `06:fb:c2:a9:7b:1e` |
| **Windows Network Category** | **`Private`** (`IPv4Connectivity: Internet`, `IPv6Connectivity: Internet`) |
| **Wi-Fi Standard & Security** | **`802.11ax` (Wi-Fi 6)**, `WPA2-Personal` (`CCMP`) |
| **Band & Channel** | **`5 GHz`**, Channel **`153`** |
| **Signal Quality / RSSI** | **`80%`** (`-65 dBm`) |
| **Negotiated PHY Link Speed** | **Receive: `576 Mbps` / Transmit: `360 Mbps`** |
| **IPv4 Address & Subnet** | **`192.168.1.192/24`** (`255.255.255.0`, LAN `192.168.1.0/24`) |
| **Assignment / Lease Window** | **DHCP** via `192.168.1.1` (`2026-12-21 20:26` -> `2026-12-25 21:04`) |
| **Default Gateway** | `192.168.1.1` (IPv6 link-local `fe80::aefb:c2ff:fea9:7b1a%17`) |
| **Configured DNS Servers** | `8.8.8.8`, `8.8.4.4`, `2001:4860:4860::8888`, `2001:4860:4860::8844` (Google Public DNS) |

#### Target TCP Port Scan

Checked listening TCP sockets for ports: **`80`, `443`, `3000`, `5173`, `8000`, `8080`, `8188`, `11434`**.
- **Result**: **0 conflicts** — none of these ports are currently bound on any interface.

**Network Findings**:
1. **`Private` Profile Confirmed**: Windows Defender Firewall inbound rules can be strictly scoped to `-Profile Private -RemoteAddress 192.168.1.0/24` (or `LocalSubnet`), ensuring zero exposure if the machine ever connects to a `Public` network.
2. **DHCP Lease & Local DNS Caveat**: `192.168.1.192` is currently dynamically leased by `192.168.1.1`, and the host uses Google DNS (`8.8.8.8`) rather than router DNS. Reserve `192.168.1.192` for MAC `70-1A-B8-E5-29-87` in the router's DHCP table (or configure a static IP inside `192.168.1.0/24`), and include both `192.168.1.192` and `bera.local` (`localhost`, `127.0.0.1`) in the local HTTPS certificate SANs.
3. **Internal Engine Isolation**: ComfyUI (`8188`) and internal backend workers (`8000`) should bind strictly to **`127.0.0.1`**; only the hardened reverse proxy / gateway (`443` or dedicated HTTPS port) should bind to `0.0.0.0` / `192.168.1.192` under the `Private` firewall rule.

---

### 2.6 Power Plan & Sleep Policy

| Setting (`powercfg`) | Active Value (AC / Plugged In) | Impact |
| :--- | :--- | :--- |
| **Active Power Scheme** | `Balanced` (`381b4222-f694-41f0-9685-ff5bb260df2e`) | Appropriate for modern Intel hybrid P/E-core scheduling & RTX 5070 zero-RPM idle. |
| **Sleep After (`STANDBYIDLE`)** | **`0 seconds` (`0x00000000` — Never / Disabled)** | **RESOLVED (verified at `22:00`)**: Host will no longer enter standby after 15 min idle while serving LAN clients. |
| **Allow Hybrid Sleep (`HYBRIDSLEEP`)** | `On` (`0x1`) | Writes hibernation file (`hiberfil.sys` present on `C:`) before sleep. |
| **Hibernate After (`HIBERNATEIDLE`)** | `0 seconds` (**Never / Disabled**) | Good — will not deep-hibernate separately. |
| **Turn Off Hard Disk After (`DISKIDLE`)** | `1200 seconds` (20 minutes) | Negligible on NVMe SSDs, can be left or set to `0`. |
| **Allow Wake Timers (`RTCWAKE`)** | `Enable` (`0x1`) | Scheduled tasks can wake host if needed. |

**Defense-in-Depth Note**:
- AC Sleep (`STANDBYIDLE`) is now verified as **`0x00000000` (Disabled / Never)**. Even so, the worker process should still hold `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` while `(queued + running) > 0` (and release when idle) as defense-in-depth in case a Windows update or power-scheme switch ever restores a nonzero sleep timer.

---

### 2.7 Installed Runtimes, CLI Tooling & Existing AI Installations

#### Developer & Infrastructure Tool Inventory

| Tool | Status | Path / Version Measured | Assessment |
| :--- | :---: | :--- | :--- |
| `python` / `py` | **Installed** | `C:\Python315\python.exe` — **Python 3.15.1** (`py -0p` lists only `3.15`) | **Incompatible as ComfyUI runtime** (too new for PyTorch/custom-node binary wheels). Keep untouched; install **Python 3.12** via `uv`. |
| `pip` | **Installed** | `C:\Python315\Scripts\pip.exe` — `pip 26.2.2` (Python 3.15) | Tied to system Python 3.15; do not use for project packages. |
| `uv` | **Missing** | — | **Install via `winget`** (`astral-sh.uv`) to manage isolated Python 3.12 + fast wheel cache on `E:`. |
| `node` | **Installed** | `C:\Program Files\nodejs\node.exe` — **v24.22.1** | Modern Node runtime ready for frontend/BFF build & dev tooling. |
| `npm` | **Installed** | `C:\Program Files\nodejs\npm.cmd` — **11.19.1** | Functional via `npm.cmd`; fix PS `ExecutionPolicy` (`RemoteSigned`) so `npm.ps1` works directly. |
| `pnpm` | **Missing** | — | Optional; install/enable via `corepack` or `npm` if frontend stack standardizes on `pnpm`. |
| `git` | **Missing** | — | **Must install** (`Git.Git` via `winget`) before cloning ComfyUI or custom nodes. |
| `ffmpeg` | **Missing** | — | **Install** (`Gyan.FFmpeg` via `winget`) for video/animation/audio format handling. |
| `caddy` | **Missing** | — | **Install** (`CaddyServer.Caddy` via `winget`) if selected as LAN HTTPS reverse proxy. |
| `mkcert` / `openssl` | **Missing** | — | Install `FiloSottile.mkcert` (or use Caddy's built-in internal PKI `root.crt`) for trusted mobile/LAN HTTPS. |
| `docker` | **Missing** | — | Not needed (native Windows deployment preferred on 32 GiB Windows 11 Pro to avoid VM RAM/VRAM overhead). |
| `ollama` | **Missing** | — | Not installed (port `11434` free if local prompt-assist LLM is added later). |
| `nvcc` | **Missing** | — | CUDA Toolkit not installed; rely on prebuilt CUDA 12.8+/13.x wheels (`sm_120`). |
| `winget` | **Installed** | `C:\Users\r4ind\AppData\Local\Microsoft\WindowsApps\winget.exe` | Ready for automated prerequisite bootstrap. |
| `choco` | **Installed** | `C:\ProgramData\chocolatey\bin\choco.exe` | Available as secondary package manager (requires elevation). |

#### Existing AI / Diffusion Software & Checkpoints Scan

Shallow directory and checkpoint scans (`.safetensors`, `.ckpt`, `.gguf`, and folder names matching `ComfyUI`, `StabilityMatrix`, `stable-diffusion`, `sd-webui`, `forge`, `invoke`, `fooocus`, `kohya`, `ollama`, `lmstudio`, `pinokio`, `huggingface`) across `C:\`, `D:\`, `E:\`, `%USERPROFILE%`, `%LOCALAPPDATA%`, and `%APPDATA%` confirmed:
- **ComfyUI / Diffusion UIs**: **None installed** anywhere on the host.
- **Diffusion / LLM Model Libraries**: **None present** (only an unrelated game OCR folder at `%LOCALAPPDATA%\GameTranslationHUD\models\meiki-cuda`).
- **`E:\Local-AI`**: Clean workspace containing only `GEMINI.md` and `docs\`.

---

## 3. Fact-Based Answers to `plan.md` Section 13 ("Open Decisions Before Implementation")

1. **Exact OS Version & Execution Constraints**
   - **Measured Fact**: **Windows 11 Pro 26H2** (`EditionID: Professional`, Build `10.0.26300`, 64-bit), user `BERA\r4ind`, default non-admin shell (`IsAdmin=False`), PowerShell 5.1 with `ExecutionPolicy = Undefined` (`Restricted`).
   - **Decision**: Deploy as a **100% native Windows stack** (no Docker/WSL2 overhead) while leveraging Windows 11 Pro capabilities (`lusrmgr.msc` least-privilege local worker account option, BitLocker protection for `E:`, `gpedit.msc`). Provide a one-time elevated (`Run as Administrator`) setup script for firewall rules and local CA trust, plus a user-scope `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` step.

2. **ComfyUI Installation Status & Target Location**
   - **Measured Fact**: **No ComfyUI or diffusion models exist on the system.**
   - **Decision**: Provision a dedicated, self-contained ComfyUI installation inside **`E:\Local-AI\runtimes\comfyui`** (or `E:\Local-AI\comfyui`) using a pinned commit, managed by **`uv` + Python 3.12**, with models centralized under **`E:\Local-AI\models`** and outputs under **`E:\Local-AI\data\outputs`**.

3. **Wi-Fi Adapter, Standard, Band & Signal Quality**
   - **Measured Fact**: **Intel Wi-Fi 6E AX211 160MHz**, connected to `ChowChow_5Ghz` via **`802.11ax` (Wi-Fi 6)** on **`5 GHz` (Channel `153`)**, **`80%` signal (`-65 dBm`)**, **`576 Mbps` RX / `360 Mbps` TX**.
   - **Decision**: Wi-Fi 6 (`5 GHz`) throughput and signal quality are fully adequate for multi-device LAN web UI usage, progressive WebP/JPEG gallery thumbnails, and full-res PNG/MP4 viewing. Serve compressed thumbnails in gallery grids so mobile browsing remains snappy over the `360 Mbps` uplink; note that an onboard **Realtek 2.5GbE** NIC is also present if wired Ethernet is ever plugged in.

4. **LAN IP, Subnet & Stable Discovery / HTTPS Addressing**
   - **Measured Fact**: **`192.168.1.192/24`** (Gateway/DHCP `192.168.1.1`), dynamically leased via DHCP (`PrefixOrigin: Dhcp`), hostname `BERA`, DNS set to `8.8.8.8`/`8.8.4.4`.
   - **Decision**: Configure a **DHCP reservation on router `192.168.1.1`** binding MAC `70-1A-B8-E5-29-87` -> `192.168.1.192`. Generate local HTTPS certificates covering `192.168.1.192`, `bera.local`, `bera`, `localhost`, and `127.0.0.1`.

5. **Windows Network Profile (`Private` vs. `Public`)**
   - **Measured Fact**: `ChowChow_5Ghz` is already classified as **`Private`**.
   - **Decision**: No profile change required. Bind internal services (`ComfyUI :8188`, internal worker APIs) strictly to `127.0.0.1`, and create a Windows Defender Firewall inbound allow rule **only** for the HTTPS reverse proxy port on `-Profile Private -RemoteAddress 192.168.1.0/24`.

6. **Actual Free Space on Each SSD & Storage Governance**
   - **Measured Fact**: `C:` NVMe has **`132.36 GiB` free / `464.00 GiB`** (`28.53%`); `D:` SATA SSD has **`104.73 GiB` free / `232.88 GiB`** (`44.97%`); `E:` KIOXIA NVMe has **`804.94 GiB` free / `931.51 GiB`** (`86.41%`).
   - **Decision**: Place 100% of Free AI Studio code, virtual environments, caches (`HF_HOME`, `TORCH_HOME`, `UV_CACHE_DIR`, `PIP_CACHE_DIR`, `TEMP`), models, SQLite DB, and outputs on **`E:\Local-AI`**. Enforce automatic storage watermarks on `E:` at **`186.30 GiB` free (20% soft warning = `618.64 GiB` usable AI budget)** and **`139.73 GiB` free (15% hard block = `665.21 GiB` usable AI budget)**.

7. **Installed Runtimes & Prerequisite Bootstrap**
   - **Measured Fact**: Node `v24.22.1`, npm `11.19.1`, `winget`, and `choco` are installed; system Python is **`3.15.1`** (prebuilt wheels exist for FastAPI/Pillow/cryptography/nvidia-ml-py, while ComfyUI/PyTorch targets Python `3.12`); **`git`, `uv`, `ffmpeg`, `caddy`, and `mkcert` are missing**; RTX 5070 requires **Blackwell `sm_120` PyTorch wheels** (CUDA `12.8+` / `13.x`) and **<= 10.0 GiB VRAM** active budgets; **AC Sleep is already disabled (`0x00000000` / Never)**.
   - **Decision**: Before Phase 1 implementation, bootstrap via `winget`:
     1. `winget install --id Git.Git -e`
     2. `winget install --id astral-sh.uv -e` (then `uv python install 3.12` with `UV_PYTHON_INSTALL_DIR=E:\Local-AI\runtimes\python`)
     3. `winget install --id Gyan.FFmpeg -e`
     4. `winget install --id CaddyServer.Caddy -e` (optional if using built-in Uvicorn + local Root CA PKI)
     5. `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force`
     6. Keep `ES_SYSTEM_REQUIRED` wake locks in the Studio worker as defense-in-depth alongside `STANDBYIDLE = 0`.
