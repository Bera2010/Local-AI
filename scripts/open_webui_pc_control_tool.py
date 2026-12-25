r"""
title: PC System Control (Admin Only)
author: Local AI Workspace
version: 1.0.0
description: Admin-only remote PC control: inspect CPU/RAM/GPU/Disk status, free VRAM, stop Local AI, schedule/cancel Windows shutdown, restart, or sleep.
"""

import ctypes
import json
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Optional

import httpx
import psutil

RUN_DIR = Path(r"E:\Local-AI\data\run")
PENDING_POWER_FILE = RUN_DIR / "pending_power.json"
PENDING_SLEEP_FILE = RUN_DIR / "pending_sleep.json"
STOP_SCRIPT = r"E:\Local-AI\scripts\stop_all.ps1"
CREATE_NO_WINDOW = 0x08000000
DETACHED_FLAGS = 0x00000008 | 0x00000200 | CREATE_NO_WINDOW  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def _require_admin(user: Optional[dict]) -> Optional[str]:
    if not isinstance(user, dict) or user.get("role") != "admin":
        return json.dumps({"error": "Access denied: admin role is strictly required for PC System Control."}, ensure_ascii=False)
    return None


def _port_open(port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            return s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        return False


class Tools:
    def __init__(self):
        pass

    def get_pc_status(self, __user__: Optional[dict] = None) -> str:
        """
        Inspect live PC health on host BERA: CPU %, RAM free/total GiB, RTX 5070 VRAM & temperature, Drive E: free space, and Local AI services status.
        """
        denied = _require_admin(__user__)
        if denied:
            return denied

        vm = psutil.virtual_memory()
        cpu_pct = psutil.cpu_percent(interval=0.2)
        disk_e = shutil.disk_usage("E:\\")

        gpu_info = "unavailable"
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,temperature.gpu,utilization.gpu", "--format=csv,noheader,nounits"],
                text=True,
                timeout=5,
                creationflags=CREATE_NO_WINDOW,
            ).strip()
            parts = [p.strip() for p in out.split(",")]
            if len(parts) >= 5:
                gpu_info = {
                    "name": parts[0],
                    "vram_used_mib": int(parts[1]),
                    "vram_total_mib": int(parts[2]),
                    "temp_c": int(parts[3]),
                    "gpu_util_pct": int(parts[4]),
                }
        except Exception:
            pass

        services = {
            "open_webui_3000": _port_open(3000),
            "caddy_https_443": _port_open(443),
            "caddy_https_8443": _port_open(8443),
            "strata_llm_8190": _port_open(8190),
            "comfyui_image_8188": _port_open(8188),
        }

        return json.dumps(
            {
                "host": "BERA",
                "cpu_percent": cpu_pct,
                "ram_free_gib": round(vm.available / 1024**3, 2),
                "ram_total_gib": round(vm.total / 1024**3, 2),
                "ram_used_percent": vm.percent,
                "gpu": gpu_info,
                "drive_e_free_gib": round(disk_e.free / 1024**3, 1),
                "drive_e_total_gib": round(disk_e.total / 1024**3, 1),
                "services": services,
                "pending_power": PENDING_POWER_FILE.is_file() or PENDING_SLEEP_FILE.is_file(),
            },
            ensure_ascii=False,
        )

    def unload_ai_vram(self, __user__: Optional[dict] = None) -> str:
        """
        Immediately unload AI models from RTX 5070 VRAM and RAM (Strata /v1/unload + ComfyUI /free) while keeping Open WebUI running.
        """
        denied = _require_admin(__user__)
        if denied:
            return denied

        freed = []
        with httpx.Client(timeout=6.0) as c:
            try:
                if c.post("http://127.0.0.1:8190/v1/unload", json={}).status_code == 200:
                    freed.append("Strata")
            except Exception:
                pass
            try:
                if c.post("http://127.0.0.1:8188/free", json={"unload_models": True, "free_memory": True}).status_code == 200:
                    freed.append("ComfyUI")
            except Exception:
                pass
        return json.dumps({"status": "ok", "freed": freed}, ensure_ascii=False)

    def stop_local_ai(self, delay_seconds: int = 5, __user__: Optional[dict] = None) -> str:
        """
        Cleanly stop all Local AI services (Open WebUI, Caddy, Strata, ComfyUI) after a short delay (default 5s) so this reply reaches the user first, releasing 100% RAM and VRAM.

        :param delay_seconds: Seconds to wait before stopping (clamped between 5 and 120 seconds).
        """
        denied = _require_admin(__user__)
        if denied:
            return denied

        delay = max(5, min(int(delay_seconds or 5), 120))
        cmd = (
            f"Start-Sleep -Seconds {delay}; "
            f"& '{STOP_SCRIPT}' -Notify"
        )
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", cmd],
            creationflags=DETACHED_FLAGS,
            close_fds=True,
        )
        return json.dumps(
            {
                "status": "scheduled",
                "action": "stop_local_ai",
                "delay_seconds": delay,
                "message": f"All Local AI services will stop cleanly in {delay} seconds (0 RAM / 0 VRAM).",
            },
            ensure_ascii=False,
        )

    def schedule_pc_power(
        self,
        action: str = "shutdown",
        delay_seconds: int = 60,
        __user__: Optional[dict] = None,
    ) -> str:
        """
        Schedule a Windows PC power action ('shutdown', 'restart', or 'sleep') with a mandatory safety countdown (minimum 30 seconds, default 60s) and graceful Local AI stop beforehand. Can be canceled anytime via cancel_pc_power().

        :param action: One of 'shutdown', 'restart', or 'sleep'.
        :param delay_seconds: Countdown seconds before executing (minimum 30, maximum 3600, default 60).
        """
        denied = _require_admin(__user__)
        if denied:
            return denied

        act = (action or "").strip().lower()
        if act not in ("shutdown", "restart", "sleep"):
            return json.dumps({"error": "Invalid action. Must be 'shutdown', 'restart', or 'sleep'."}, ensure_ascii=False)

        delay = max(30, min(int(delay_seconds or 60), 3600))
        RUN_DIR.mkdir(parents=True, exist_ok=True)

        if act in ("shutdown", "restart"):
            flag = "/s" if act == "shutdown" else "/r"
            # Cancel any previous timer first so the new timer succeeds cleanly
            subprocess.run(["shutdown.exe", "/a"], capture_output=True, creationflags=CREATE_NO_WINDOW)
            res = subprocess.run(
                [
                    "shutdown.exe", flag, "/t", str(delay),
                    "/c", f"Local AI Admin scheduled {act} in {delay}s. Run cancel_pc_power or 'shutdown /a' to abort.",
                ],
                capture_output=True,
                text=True,
                creationflags=CREATE_NO_WINDOW,
            )
            if res.returncode != 0:
                return json.dumps({"error": f"shutdown.exe failed ({res.returncode}): {res.stderr.strip() or res.stdout.strip()}"}, ensure_ascii=False)

            # Stop AI models cleanly ~15s before OS shutdown, ONLY if still not canceled
            PENDING_POWER_FILE.write_text(
                json.dumps({"action": act, "scheduled_at": time.time(), "delay_seconds": delay}),
                encoding="utf-8",
            )
            pre_wait = max(5, delay - 15)
            prep_cmd = (
                f"$m = '{PENDING_POWER_FILE}'; "
                f"for ($i = 0; $i -lt {pre_wait}; $i++) {{ if (-not (Test-Path $m)) {{ exit 0 }}; Start-Sleep -Seconds 1 }}; "
                f"if (-not (Test-Path $m)) {{ exit 0 }}; "
                f"Remove-Item -Force $m -ErrorAction SilentlyContinue; "
                f"try {{ Invoke-RestMethod -Uri 'http://127.0.0.1:8190/v1/unload' -Method Post -ContentType 'application/json' -Body '{{}}' -TimeoutSec 3 | Out-Null }} catch {{}}; "
                f"try {{ Invoke-RestMethod -Uri 'http://127.0.0.1:8188/free' -Method Post -ContentType 'application/json' -Body '{{\"unload_models\":true,\"free_memory\":true}}' -TimeoutSec 3 | Out-Null }} catch {{}}"
            )
            subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", prep_cmd],
                creationflags=DETACHED_FLAGS,
                close_fds=True,
            )
            return json.dumps(
                {
                    "status": "scheduled",
                    "action": act,
                    "delay_seconds": delay,
                    "cancel_hint": "Call cancel_pc_power() or run 'shutdown /a' before countdown expires.",
                },
                ensure_ascii=False,
            )

        # Sleep mode: cancelable via PENDING_SLEEP_FILE marker; uses WinForms Suspend (true Sleep, not Hibernate)
        marker_data = {"action": "sleep", "scheduled_at": time.time(), "delay_seconds": delay}
        PENDING_SLEEP_FILE.write_text(json.dumps(marker_data), encoding="utf-8")
        sleep_cmd = (
            f"$m = '{PENDING_SLEEP_FILE}'; "
            f"for ($i = 0; $i -lt {delay}; $i++) {{ if (-not (Test-Path $m)) {{ exit 0 }}; Start-Sleep -Seconds 1 }}; "
            f"if (-not (Test-Path $m)) {{ exit 0 }}; "
            f"Remove-Item -Force $m -ErrorAction SilentlyContinue; "
            f"& '{STOP_SCRIPT}'; "
            f"Add-Type -AssemblyName System.Windows.Forms; "
            f"[System.Windows.Forms.Application]::SetSuspendState('Suspend', $false, $false)"
        )
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", sleep_cmd],
            creationflags=DETACHED_FLAGS,
            close_fds=True,
        )
        return json.dumps(
            {
                "status": "scheduled",
                "action": "sleep",
                "delay_seconds": delay,
                "cancel_hint": "Call cancel_pc_power() before countdown expires to abort sleep.",
            },
            ensure_ascii=False,
        )

    def cancel_pc_power(self, __user__: Optional[dict] = None) -> str:
        """
        Immediately cancel any pending Windows shutdown, restart, or sleep scheduled by schedule_pc_power().
        """
        denied = _require_admin(__user__)
        if denied:
            return denied

        canceled = []
        res = subprocess.run(["shutdown.exe", "/a"], capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
        if res.returncode == 0:
            canceled.append("windows_shutdown_or_restart")
        if PENDING_POWER_FILE.is_file():
            try:
                PENDING_POWER_FILE.unlink()
            except Exception:
                pass
        if PENDING_SLEEP_FILE.is_file():
            try:
                PENDING_SLEEP_FILE.unlink()
                canceled.append("pending_sleep")
            except Exception:
                pass
        return json.dumps(
            {
                "status": "ok",
                "canceled": canceled,
                "message": f"Canceled: {', '.join(canceled)}" if canceled else "No pending shutdown/restart/sleep was active.",
            },
            ensure_ascii=False,
        )
