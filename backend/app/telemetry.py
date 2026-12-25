from __future__ import annotations

import ctypes
import shutil
import subprocess
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings

CREATE_NO_WINDOW = 0x08000000


def get_disk_stats(path: Path) -> dict[str, Any]:
    target = path if path.exists() else path.anchor or path.parent
    usage = shutil.disk_usage(target)
    gib = 1024**3
    return {
        "path": str(target),
        "total_gib": round(usage.total / gib, 2),
        "free_gib": round(usage.free / gib, 2),
        "used_pct": round((usage.used / usage.total) * 100, 1) if usage.total else 0.0,
    }


def get_ram_stats() -> dict[str, Any]:
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    try:
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        gib = 1024**3
        return {
            "total_gib": round(stat.ullTotalPhys / gib, 2),
            "free_gib": round(stat.ullAvailPhys / gib, 2),
            "commit_free_gib": round(stat.ullAvailPageFile / gib, 2),
            "used_pct": float(stat.dwMemoryLoad),
        }
    except Exception:
        return {"total_gib": None, "free_gib": None, "commit_free_gib": None, "used_pct": None}


def get_gpu_stats() -> dict[str, Any]:
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,memory.free,temperature.gpu,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return {"available": False, "error": proc.stderr.strip() or "nvidia-smi failed"}
        line = proc.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        return {
            "available": True,
            "name": parts[0],
            "vram_total_mib": int(float(parts[1])),
            "vram_used_mib": int(float(parts[2])),
            "vram_free_mib": int(float(parts[3])),
            "temp_c": int(float(parts[4])),
            "util_pct": int(float(parts[5])),
        }
    except Exception as exc:
        return {"available": False, "error": str(exc)}


def collect_telemetry(settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    return {
        "gpu": get_gpu_stats(),
        "ram": get_ram_stats(),
        "disks": {
            "data": get_disk_stats(cfg.data_dir),
            "system": get_disk_stats(Path("C:\\")),
        },
    }
