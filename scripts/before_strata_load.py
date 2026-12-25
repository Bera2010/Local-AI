r"""Pre-load hook executed by Strata (`before_load`) before loading Qwen4 into VRAM/RAM.

1. Tells ComfyUI (`127.0.0.1:8188/free`) to unload diffusion/text-encoder models and run GC.
2. Waits until ComfyUI finishes releasing VRAM and Windows Commit memory (up to 5s)
   so Strata 128K never hits `[pinned-memory-exhausted]` right after image generation/editing.
"""

import ctypes
import json
import sys
import time
import urllib.request


COMFY_BASE = "http://127.0.0.1:8188"


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _mem_gib():
    m = _MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys / (1024**3), m.ullAvailPageFile / (1024**3)


def _comfy_vram_used_mib():
    try:
        with urllib.request.urlopen(f"{COMFY_BASE}/system_stats", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        devs = data.get("devices") or []
        if devs:
            d = devs[0]
            tot = float(d.get("vram_total") or 0)
            free = float(d.get("vram_free") or 0)
            if tot > 0:
                return max(0.0, (tot - free) / (1024**2))
    except Exception:
        return None
    return 0.0


def _post_comfy_free():
    payload = json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8")
    req = urllib.request.Request(
        f"{COMFY_BASE}/free",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            resp.read()
        return True
    except Exception:
        return False


def main() -> int:
    vram_before = _comfy_vram_used_mib()
    if vram_before is None:
        # ComfyUI is not running (e.g., Chat-Only mode); nothing to wait for.
        return 0

    if not _post_comfy_free():
        return 0

    # If ComfyUI was actively holding models/VRAM (>1.8 GiB used), give PyTorch/GC time to release Commit & VRAM.
    deadline = time.monotonic() + 5.0
    min_wait_until = time.monotonic() + (1.6 if vram_before > 1800 else 0.3)
    second_free_done = False

    while time.monotonic() < deadline:
        time.sleep(0.35)
        now = time.monotonic()
        if not second_free_done and now >= min_wait_until and vram_before > 1800:
            _post_comfy_free()
            second_free_done = True
            time.sleep(0.5)
        vram_now = _comfy_vram_used_mib()
        ram_free, commit_free = _mem_gib()
        if now >= min_wait_until:
            if (vram_now is None or vram_now < 2200) and commit_free >= 12.0:
                break
            if second_free_done and ram_free >= 14.0 and commit_free >= 10.0:
                break
    return 0


if __name__ == "__main__":
    sys.exit(main())
