r"""Local AI System Tray Manager (100% on drive E:, 0 VRAM, ~25 MB RAM only while open).

Features:
- 1-click Start Full (Chat + Image), Start Chat-Only (low RAM), Stop All (0 RAM / 0 VRAM)
- Color-coded live tray icon (Green=Full, Blue=Chat-Only, Amber=Busy, Gray=Stopped)
- Toggleable "Auto-Stop after 2h idle" (DEFAULT = OFF), persisted in E:\Local-AI\data\run\manager_settings.json
- Instant VRAM unload button, PC browser launcher, Phone LAN URL copy, Weekly Update check trigger
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx
import pystray
from PIL import Image, ImageDraw

ROOT = Path(r"E:\Local-AI")
SCRIPTS = ROOT / "scripts"
RUN_DIR = ROOT / "data" / "run"
LOG_DIR = ROOT / "data" / "logs"
REPORT_HTML = ROOT / "data" / "reports" / "update_report_latest.html"
REPORT_MD = ROOT / "data" / "reports" / "update_report_latest.md"
UPDATE_STATE_JSON = ROOT / "data" / "reports" / "update_state.json"
SETTINGS_FILE = RUN_DIR / "manager_settings.json"

PC_URL = "http://127.0.0.1:3000"
PHONE_URL = "https://192.168.1.192"
CA_URL = "https://192.168.1.192/rootCA.crt"
IDLE_LIMIT_SECONDS = 2 * 60 * 60  # 2 hours

# Log files whose modification times indicate real inference/image generation
WEBUI_DB = ROOT / "data" / "open-webui" / "webui.db"
ACTIVITY_WATCH_FILES = [
    ROOT / "runtimes" / "strata" / "control" / "strata-qwen4-35b-a3b-ud-iq4_xs.log",
    LOG_DIR / "strata.log",
    LOG_DIR / "comfyui.log",
]

CREATE_NO_WINDOW = 0x08000000


def _ensure_single_instance() -> bool:
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\LocalAI_BERA_TrayManager_v1")
    last_err = ctypes.windll.kernel32.GetLastError()
    # ERROR_ALREADY_EXISTS = 183
    return last_err != 183 and bool(mutex)


def _port_open(port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.35)
            return s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        return False


def _make_icon_image(state: str, has_updates: bool = False) -> Image.Image:
    colors = {
        "full": (34, 197, 94),       # Green
        "chat": (56, 189, 248),      # Sky Blue
        "busy": (245, 158, 11),      # Amber
        "stopped": (100, 116, 139),  # Slate Gray
    }
    fill = colors.get(state, colors["stopped"])
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(15, 23, 42, 255), outline=fill, width=6)
    draw.ellipse((18, 18, 46, 46), fill=fill)
    if has_updates:
        # Orange notification badge in top-right corner when updates are available
        draw.ellipse((40, 2, 62, 24), fill=(249, 115, 22, 255), outline=(15, 23, 42, 255), width=3)
    return img


def _copy_to_clipboard(text: str) -> None:
    try:
        subprocess.run(["clip.exe"], input=text.encode("utf-8"), check=False, creationflags=CREATE_NO_WINDOW)
    except Exception:
        pass


class TrayManager:
    def __init__(self) -> None:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.settings = self._load_settings()
        self.busy = False
        self.state = self._detect_state()
        self.updates_count = self._read_updates_count()
        self.last_activity_ts = time.time()
        self._file_mtimes = self._snapshot_mtimes()
        self._stop_event = threading.Event()
        self.icon: pystray.Icon | None = None

    def _load_settings(self) -> dict:
        defaults = {"auto_stop_2h_enabled": False, "idle_minutes": 120}
        if SETTINGS_FILE.is_file():
            try:
                loaded = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    defaults.update(loaded)
            except Exception:
                pass
        else:
            self._save_settings(defaults)
        return defaults

    def _save_settings(self, data: dict | None = None) -> None:
        obj = data if data is not None else self.settings
        SETTINGS_FILE.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

    def _snapshot_mtimes(self) -> dict[str, float]:
        snap: dict[str, float] = {}
        for p in ACTIVITY_WATCH_FILES:
            try:
                if p.exists():
                    snap[str(p)] = p.stat().st_mtime
            except Exception:
                pass
        # Track actual user chat updates in SQLite (immune to background tab/scheduler noise)
        if WEBUI_DB.is_file():
            try:
                conn = sqlite3.connect(f"file:{WEBUI_DB}?mode=ro", uri=True, timeout=1.0)
                row = conn.execute("SELECT MAX(updated_at) FROM chat").fetchone()
                conn.close()
                if row and row[0]:
                    snap["db_chat_max_updated_at"] = float(row[0])
            except Exception:
                pass
        return snap

    def _detect_state(self) -> str:
        if self.busy:
            return "busy"
        ow = _port_open(3000)
        st = _port_open(8190)
        cf = _port_open(8188)
        if ow and st and cf:
            return "full"
        if ow and st:
            return "chat"
        if ow or st or cf or _port_open(8443):
            return "chat"
        return "stopped"

    def _read_updates_count(self) -> int:
        if not UPDATE_STATE_JSON.is_file():
            return 0
        try:
            d = json.loads(UPDATE_STATE_JSON.read_text(encoding="utf-8"))
            return len(d.get("updates_found") or [])
        except Exception:
            return 0

    def _status_label(self) -> str:
        st_map = {
            "full": "Đang chạy (Full: Chat + Ảnh)",
            "chat": "Đang chạy (Chỉ Chat - Nhẹ RAM)",
            "busy": "Đang xử lý...",
            "stopped": "Đang TẮT (0 RAM / 0 VRAM)",
        }
        auto_lbl = "BẬT" if self.settings.get("auto_stop_2h_enabled") else "TẮT"
        idle_info = ""
        if self.state in ("full", "chat") and self.settings.get("auto_stop_2h_enabled"):
            rem_min = max(0, int((IDLE_LIMIT_SECONDS - (time.time() - self.last_activity_ts)) / 60))
            idle_info = f" (còn ~{rem_min}p)"
        upd_info = f" | 🆕 {self.updates_count} update" if self.updates_count > 0 else ""
        return f"Local AI: {st_map.get(self.state, self.state)} | Tự tắt 2h: {auto_lbl}{idle_info}{upd_info}"

    def _refresh_icon(self) -> None:
        if self.icon is None:
            return
        self.icon.icon = _make_icon_image(self.state, has_updates=self.updates_count > 0)
        self.icon.title = self._status_label()[:127]
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def _notify(self, title: str, message: str) -> None:
        if self.icon is not None:
            try:
                self.icon.notify(message, title)
                return
            except Exception:
                pass
        try:
            subprocess.Popen(
                [
                    "powershell", "-NoProfile", "-WindowStyle", "Hidden",
                    "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / "notify_toast.ps1"),
                    "-Title", title, "-Message", message,
                ],
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception:
            pass

    def _run_ps1_async(self, script_name: str, extra_args: list[str], on_done_msg: tuple[str, str] | None = None) -> None:
        if self.busy:
            return

        def _worker():
            self.busy = True
            self.state = "busy"
            self._refresh_icon()
            try:
                cmd = [
                    "powershell", "-NoProfile", "-WindowStyle", "Hidden",
                    "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / script_name),
                    *extra_args,
                ]
                subprocess.run(cmd, creationflags=CREATE_NO_WINDOW, check=False)
                self.last_activity_ts = time.time()
                self._file_mtimes = self._snapshot_mtimes()
                if on_done_msg:
                    self._notify(*on_done_msg)
            finally:
                self.busy = False
                self.state = self._detect_state()
                self._refresh_icon()

        threading.Thread(target=_worker, daemon=True).start()

    # --- Menu Actions ---
    def on_start_full(self, icon=None, item=None) -> None:
        self._notify("Local AI", "Đang bật Full (Chat + Tạo/Sửa ảnh)... (~10 giây)")
        self._run_ps1_async("start_all.ps1", ["-OpenBrowser", "-Notify"])

    def on_start_chat_only(self, icon=None, item=None) -> None:
        self._notify("Local AI", "Đang bật chế độ Chỉ Chat (nhẹ RAM)... (~10 giây)")
        self._run_ps1_async("start_all.ps1", ["-ChatOnly", "-OpenBrowser", "-Notify"])

    def on_stop_all(self, icon=None, item=None) -> None:
        self._run_ps1_async("stop_all.ps1", ["-Notify"])

    def on_open_pc(self, icon=None, item=None) -> None:
        if self._detect_state() == "stopped":
            self._notify("Local AI đang TẮT", "Hãy bấm '🟢 Bật Full' hoặc '⚡ Bật Chỉ Chat' trước khi mở trình duyệt.")
            return
        webbrowser.open(PC_URL)

    def on_open_krita(self, icon=None, item=None) -> None:
        self._notify("Krita AI Canvas", "Đang mở Krita 6 Portable (Qwen-Image 2.1 Turbo Canvas)...")
        subprocess.Popen(
            [
                "powershell", "-NoProfile", "-WindowStyle", "Hidden",
                "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / "start_krita.ps1"),
            ],
            creationflags=CREATE_NO_WINDOW,
        )

    def on_copy_phone(self, icon=None, item=None) -> None:
        _copy_to_clipboard(PHONE_URL)
        self._notify("Đã copy link điện thoại", f"{PHONE_URL} (iPhone cũng dùng được https://bera.local)")

    def on_copy_ca_url(self, icon=None, item=None) -> None:
        _copy_to_clipboard(CA_URL)
        self._notify("Đã copy link cài chứng chỉ điện thoại", f"Mở bằng Safari/Chrome trên ĐT: {CA_URL}")

    def on_install_pc_cert(self, icon=None, item=None) -> None:
        subprocess.Popen(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(SCRIPTS / "install_pc_cert.ps1"),
            ]
        )

    def on_free_vram(self, icon=None, item=None) -> None:
        def _worker():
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
            msg = f"Đã xả VRAM/RAM của: {', '.join(freed)}." if freed else "Không có model nào đang nạp trong VRAM."
            self._notify("Giải phóng VRAM", msg)

        threading.Thread(target=_worker, daemon=True).start()

    def on_toggle_auto_stop(self, icon=None, item=None) -> None:
        cur = bool(self.settings.get("auto_stop_2h_enabled", False))
        self.settings["auto_stop_2h_enabled"] = not cur
        self._save_settings()
        self.last_activity_ts = time.time()
        self._refresh_icon()
        if self.settings["auto_stop_2h_enabled"]:
            self._notify("Tự động tắt sau 2h: ĐÃ BẬT", "Hệ thống sẽ tự tắt sạch nếu không có hoạt động trong 2 giờ.")
        else:
            self._notify("Tự động tắt sau 2h: ĐÃ TẮT", "Hệ thống sẽ chỉ tắt khi bạn bấm nút Tắt sạch.")

    def on_check_updates(self, icon=None, item=None) -> None:
        self._notify("Kiểm tra cập nhật", "Đang kiểm tra Open WebUI, Strata, ComfyUI và model Qwen...")

        def _run_chk():
            subprocess.run(
                [
                    "powershell", "-NoProfile", "-WindowStyle", "Hidden",
                    "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / "check_updates.ps1"),
                    "-NotifyAlways", "-OpenReport",
                ],
                creationflags=CREATE_NO_WINDOW,
                check=False,
            )
            self.updates_count = self._read_updates_count()
            self._refresh_icon()

        threading.Thread(target=_run_chk, daemon=True).start()

    def on_open_report(self, icon=None, item=None) -> None:
        if REPORT_HTML.is_file():
            webbrowser.open(REPORT_HTML.as_uri())
        elif REPORT_MD.is_file():
            os.startfile(str(REPORT_MD))
        else:
            self.on_check_updates()

    def on_open_logs(self, icon=None, item=None) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(LOG_DIR))

    def on_exit(self, icon=None, item=None) -> None:
        self._stop_event.set()
        if self.icon is not None:
            self.icon.stop()

    # --- Background Monitor (Icon State + Optional 2h Auto-Stop) ---
    def _monitor_loop(self) -> None:
        while not self._stop_event.wait(15.0):
            if self.busy:
                continue

            new_state = self._detect_state()
            new_upd = self._read_updates_count()
            if new_state != self.state or new_upd != self.updates_count:
                if self.state == "stopped" and new_state in ("full", "chat"):
                    self.last_activity_ts = time.time()
                self.state = new_state
                self.updates_count = new_upd
                self._refresh_icon()

            # Track real activity (DB writes / LLM log / ComfyUI log)
            cur_mtimes = self._snapshot_mtimes()
            if cur_mtimes != self._file_mtimes:
                self._file_mtimes = cur_mtimes
                self.last_activity_ts = time.time()

            # Check 2h auto-stop ONLY when user explicitly enabled it
            if self.state in ("full", "chat") and self.settings.get("auto_stop_2h_enabled", False):
                idle_sec = time.time() - self.last_activity_ts
                if idle_sec >= IDLE_LIMIT_SECONDS:
                    self._run_ps1_async(
                        "stop_all.ps1",
                        [],
                        on_done_msg=(
                            "Local AI đã tự động tắt (2h rảnh)",
                            "Không phát hiện hoạt động trong 2 giờ — đã trả 100% RAM và VRAM.",
                        ),
                    )
                else:
                    # Keep tooltip countdown fresh
                    self._refresh_icon()

    def run(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem(lambda item: self._status_label(), None, enabled=False),
            pystray.MenuItem(
                lambda item: f"🆕 Có {self.updates_count} bản cập nhật mới — Bấm xem báo cáo",
                self.on_open_report,
                visible=lambda item: self.updates_count > 0,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("🟢 Bật Full (Chat + Ảnh)", self.on_start_full),
            pystray.MenuItem("⚡ Bật Chỉ Chat (Nhẹ RAM)", self.on_start_chat_only),
            pystray.MenuItem("🔴 Tắt sạch toàn bộ (0 RAM / VRAM)", self.on_stop_all),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("🌐 Mở trên PC (127.0.0.1:3000)", self.on_open_pc, default=True),
            pystray.MenuItem("🎨 Mở Krita AI Canvas (Sửa ảnh Inpaint/Layer)", self.on_open_krita),
            pystray.MenuItem("📱 Copy link điện thoại (https://192.168.1.192)", self.on_copy_phone),
            pystray.MenuItem("📜 Copy link cài chứng chỉ ĐT (rootCA.crt)", self.on_copy_ca_url),
            pystray.MenuItem("🔐 Cài chứng chỉ lên PC này (hết Unsafe)", self.on_install_pc_cert),
            pystray.MenuItem("🧹 Giải phóng VRAM ngay", self.on_free_vram),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Tự động tắt sau 2 giờ rảnh",
                self.on_toggle_auto_stop,
                checked=lambda item: bool(self.settings.get("auto_stop_2h_enabled", False)),
            ),
            pystray.MenuItem("🔄 Kiểm tra cập nhật ngay", self.on_check_updates),
            pystray.MenuItem("📄 Xem báo cáo cập nhật mới nhất", self.on_open_report),
            pystray.MenuItem("📂 Mở thư mục Logs", self.on_open_logs),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("❌ Thoát Tray Icon", self.on_exit),
        )

        self.icon = pystray.Icon(
            "LocalAI_BERA",
            _make_icon_image(self.state, has_updates=self.updates_count > 0),
            self._status_label()[:127],
            menu,
        )
        threading.Thread(target=self._monitor_loop, daemon=True).start()
        self.icon.run()


def main() -> int:
    os.environ["TEMP"] = r"E:\Local-AI\data\temp\open_webui"
    os.environ["TMP"] = r"E:\Local-AI\data\temp\open_webui"
    if not _ensure_single_instance():
        return 0
    TrayManager().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
