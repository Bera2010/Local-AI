r"""Weekly Update Checker for Local AI (Open WebUI, Strata, ComfyUI, Qwen LLM & Qwen-Image).

Strictly read-only against remote APIs — NEVER auto-updates or downloads large weights.
Writes report to E:\Local-AI\data\reports\update_report_latest.md and optionally triggers a Windows Toast.
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.metadata
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import httpx

REPORT_DIR = Path(r"E:\Local-AI\data\reports")
REPORT_MD = REPORT_DIR / "update_report_latest.md"
STATE_JSON = REPORT_DIR / "update_state.json"
NOTIFY_PS1 = Path(r"E:\Local-AI\scripts\notify_toast.ps1")

PINNED_QWEN4_REPO = "unsloth/Qwen4-35B-A3B-GGUF"
PINNED_QWEN4_SHA = "252c8a4e6592fd0e6e9a603f0230eb55eddcbe5c"


def _parse_ver_tuple(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", (v or "").lstrip("vV"))
    return tuple(int(n) for n in nums[:4]) if nums else (0,)


def _is_newer(latest: str, current: str) -> bool:
    if not latest or not current or latest in ("unknown", "error"):
        return False
    return _parse_ver_tuple(latest) > _parse_ver_tuple(current)


def _installed_versions() -> dict[str, str]:
    # 1. Open WebUI
    try:
        ow_ver = importlib.metadata.version("open-webui")
    except Exception:
        ow_ver = "unknown"

    # 2. Strata Control + Engine
    strata_ver = "unknown"
    sc_init = Path(r"E:\Local-AI\runtimes\strata\control\strata_cli\__init__.py")
    if sc_init.is_file():
        m = re.search(r'PRODUCT_VERSION\s*=\s*"([^"]+)"', sc_init.read_text(encoding="utf-8", errors="ignore"))
        if m:
            strata_ver = m.group(1)

    strata_eng = "unknown"
    bj = Path(r"E:\Local-AI\runtimes\strata\q4_lite_engine\BUILD.json")
    if bj.is_file():
        try:
            strata_eng = json.loads(bj.read_text(encoding="utf-8")).get("version", "unknown")
        except Exception:
            pass

    # 3. ComfyUI
    comfy_ver = "unknown"
    cv = Path(r"E:\Local-AI\runtimes\comfyui\ComfyUI_windows_portable\ComfyUI\comfyui_version.py")
    if cv.is_file():
        m = re.search(r'__version__\s*=\s*"([^"]+)"', cv.read_text(encoding="utf-8", errors="ignore"))
        if m:
            comfy_ver = m.group(1)

    return {
        "open_webui": ow_ver,
        "strata": strata_ver,
        "strata_engine": strata_eng,
        "comfyui": comfy_ver,
    }


def check_all() -> dict:
    installed = _installed_versions()
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    headers = {"User-Agent": "LocalAI-UpdateChecker/1.0"}

    results: dict = {
        "checked_at": now_str,
        "components": [],
        "qwen_llm_repo": {},
        "qwen_llm_new_models": [],
        "qwen_image_models": [],
        "updates_found": [],
    }

    with httpx.Client(timeout=12.0, headers=headers, follow_redirects=True) as client:
        # 1. Open WebUI (PyPI)
        ow_latest, ow_url, ow_err = "unknown", "https://github.com/open-webui/open-webui/releases", ""
        try:
            r = client.get("https://pypi.org/pypi/open-webui/json")
            r.raise_for_status()
            ow_latest = r.json()["info"]["version"]
        except Exception as e:
            ow_err = str(e)
        ow_up = _is_newer(ow_latest, installed["open_webui"])
        results["components"].append({
            "name": "Open WebUI",
            "installed": installed["open_webui"],
            "latest": ow_latest,
            "has_update": ow_up,
            "url": ow_url,
            "error": ow_err,
        })
        if ow_up:
            results["updates_found"].append(f"Open WebUI {installed['open_webui']} -> {ow_latest}")

        # 2. Strata (GitHub Niko1221/Strata)
        st_latest, st_url, st_err = "unknown", "https://github.com/Niko1221/Strata/releases", ""
        try:
            r = client.get("https://api.github.com/repos/Niko1221/Strata/releases/latest")
            r.raise_for_status()
            d = r.json()
            st_latest = (d.get("tag_name") or "").lstrip("vV")
            st_url = d.get("html_url") or st_url
        except Exception as e:
            st_err = str(e)
        st_up = _is_newer(st_latest, installed["strata"])
        results["components"].append({
            "name": f"Strata (engine {installed['strata_engine']})",
            "installed": installed["strata"],
            "latest": st_latest,
            "has_update": st_up,
            "url": st_url,
            "error": st_err,
        })
        if st_up:
            results["updates_found"].append(f"Strata {installed['strata']} -> {st_latest}")

        # 3. ComfyUI (GitHub comfyanonymous/ComfyUI)
        cf_latest, cf_url, cf_err = "unknown", "https://github.com/comfyanonymous/ComfyUI/releases", ""
        try:
            r = client.get("https://api.github.com/repos/comfyanonymous/ComfyUI/releases/latest")
            r.raise_for_status()
            d = r.json()
            cf_latest = (d.get("tag_name") or "").lstrip("vV")
            cf_url = d.get("html_url") or cf_url
        except Exception as e:
            cf_err = str(e)
        cf_up = _is_newer(cf_latest, installed["comfyui"])
        results["components"].append({
            "name": "ComfyUI",
            "installed": installed["comfyui"],
            "latest": cf_latest,
            "has_update": cf_up,
            "url": cf_url,
            "error": cf_err,
        })
        if cf_up:
            results["updates_found"].append(f"ComfyUI {installed['comfyui']} -> {cf_latest}")

        # 4. Qwen4-35B-A3B GGUF repo updates + new Qwen chat/MoE models
        try:
            r = client.get(f"https://huggingface.co/api/models/{PINNED_QWEN4_REPO}")
            r.raise_for_status()
            d = r.json()
            cur_sha = d.get("sha") or ""
            last_mod = (d.get("lastModified") or "")[:10]
            changed = bool(cur_sha and cur_sha != PINNED_QWEN4_SHA)
            results["qwen_llm_repo"] = {
                "repo": PINNED_QWEN4_REPO,
                "installed_sha": PINNED_QWEN4_SHA[:10],
                "latest_sha": cur_sha[:10],
                "last_modified": last_mod,
                "changed": changed,
                "url": f"https://huggingface.co/{PINNED_QWEN4_REPO}",
            }
            if changed:
                results["updates_found"].append(f"Qwen4-35B-A3B GGUF repo co commit moi ({last_mod})")
        except Exception as e:
            results["qwen_llm_repo"] = {"repo": PINNED_QWEN4_REPO, "error": str(e)}

        # Check official Qwen org + unsloth for newer Qwen4/Qwen5 releases
        seen_llm = set()
        for author, query in [("Qwen", "Qwen4"), ("Qwen", "Qwen5"), ("unsloth", "Qwen4"), ("unsloth", "Qwen5")]:
            try:
                r = client.get(
                    "https://huggingface.co/api/models",
                    params={"author": author, "search": query, "sort": "lastModified", "direction": "-1", "limit": 8},
                )
                r.raise_for_status()
                for item in r.json():
                    mid = item.get("id") or ""
                    lm = (item.get("lastModified") or "")[:10]
                    if mid and mid not in seen_llm:
                        seen_llm.add(mid)
                        results["qwen_llm_new_models"].append({
                            "id": mid,
                            "last_modified": lm,
                            "url": f"https://huggingface.co/{mid}",
                        })
                        if any(tag in mid.lower() for tag in ("qwen4.1", "qwen4.5", "qwen5")):
                            results["updates_found"].append(f"Model Qwen LLM moi: {mid}")
            except Exception:
                pass

        # 5. Qwen-Image official releases on Hugging Face (Qwen + Comfy-Org)
        seen_img = set()
        for author in ("Qwen", "Comfy-Org"):
            try:
                r = client.get(
                    "https://huggingface.co/api/models",
                    params={"author": author, "search": "Qwen-Image", "sort": "lastModified", "direction": "-1", "limit": 8},
                )
                r.raise_for_status()
                for item in r.json():
                    mid = item.get("id") or ""
                    lm = (item.get("lastModified") or "")[:10]
                    if mid and mid not in seen_img:
                        seen_img.add(mid)
                        results["qwen_image_models"].append({
                            "id": mid,
                            "last_modified": lm,
                            "url": f"https://huggingface.co/{mid}",
                        })
                        if any(v in mid.lower() for v in ("2.2", "2.5", "3.0", "qwen-image-3")):
                            results["updates_found"].append(f"Model anh moi: {mid}")
            except Exception:
                pass

    return results


def write_report(data: dict) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Báo cáo Kiểm tra Cập nhật — Local AI (`E:\\Local-AI`)",
        f"**Thời điểm kiểm tra:** {data['checked_at']}",
        "",
        "## 1. Phần mềm cốt lõi (Chỉ báo cáo — không tự ghi đè)",
        "| Thành phần | Đang cài | Mới nhất | Trạng thái | Link |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ]
    for c in data["components"]:
        if c.get("error"):
            st = f"⚠️ Lỗi kiểm tra"
        elif c["has_update"]:
            st = "🆕 **CÓ BẢN MỚI**"
        else:
            st = "✅ Mới nhất"
        lines.append(f"| {c['name']} | `{c['installed']}` | `{c['latest']}` | {st} | {c['url']} |")

    lines += ["", "## 2. Model Qwen Chat (LLM)"]
    qr = data.get("qwen_llm_repo") or {}
    if qr.get("error"):
        lines.append(f"- ⚠️ Không kiểm tra được `{PINNED_QWEN4_REPO}`: {qr['error']}")
    else:
        st_txt = "🆕 **Repo có commit mới**" if qr.get("changed") else "✅ Đang dùng đúng bản mới nhất"
        lines.append(
            f"- **Repo đang dùng:** `{qr.get('repo')}` — SHA đang dùng `{qr.get('installed_sha')}` vs mới nhất `{qr.get('latest_sha')}` (cập nhật `{qr.get('last_modified')}`) → {st_txt}"
        )

    if data.get("qwen_llm_new_models"):
        lines.append("- **Các bản Qwen GGUF (unsloth) mới cập nhật gần đây:**")
        for m in data["qwen_llm_new_models"][:6]:
            lines.append(f"  - `{m['id']}` (`{m['last_modified']}`) — {m['url']}")

    lines += ["", "## 3. Model Qwen-Image (Tạo & Sửa ảnh)"]
    if data.get("qwen_image_models"):
        for m in data["qwen_image_models"][:6]:
            lines.append(f"- `{m['id']}` (`{m['last_modified']}`) — {m['url']}")
    else:
        lines.append("- Chưa ghi nhận bản phát hành chính thức mới hơn `Qwen-Image 2.1 Turbo`.")

    lines += ["", "---"]
    if data["updates_found"]:
        lines.append(f"**Tổng kết:** Phát hiện **{len(data['updates_found'])} mục có cập nhật mới**:")
        for u in data["updates_found"]:
            lines.append(f"- {u}")
    else:
        lines.append("**Tổng kết:** ✅ Tất cả phần mềm và model chính đều đang ở bản mới nhất.")

    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    STATE_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return REPORT_MD


def send_toast(title: str, message: str) -> None:
    if not NOTIFY_PS1.is_file():
        return
    try:
        subprocess.run(
            [
                "powershell", "-NoProfile", "-WindowStyle", "Hidden",
                "-ExecutionPolicy", "Bypass", "-File", str(NOTIFY_PS1),
                "-Title", title, "-Message", message,
            ],
            timeout=10,
            creationflags=0x08000000,
        )
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Local AI software and Qwen model updates.")
    parser.add_argument("--notify-always", action="store_true", help="Show Windows toast even if already up to date.")
    parser.add_argument("--open-report", action="store_true", help="Open report after checking.")
    args = parser.parse_args()

    # Keep any Python temp strictly on E:
    os.environ["TEMP"] = r"E:\Local-AI\data\temp\open_webui"
    os.environ["TMP"] = r"E:\Local-AI\data\temp\open_webui"

    data = check_all()
    report_path = write_report(data)

    updates = data["updates_found"]
    if updates:
        summary = "; ".join(updates[:3])
        if len(updates) > 3:
            summary += f" (+{len(updates)-3} muc khac)"
        print(f"[UPDATES FOUND] {summary}")
        send_toast("Local AI co ban cap nhat moi!", f"{summary} | Xem: {report_path}")
    else:
        print(f"[UP TO DATE] Checked at {data['checked_at']}. Report: {report_path}")
        if args.notify_always:
            send_toast("Local AI da o ban moi nhat", f"Da kiem tra Open WebUI, Strata, ComfyUI & Qwen ({data['checked_at']}).")

    if args.open_report:
        try:
            os.startfile(str(report_path))
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
