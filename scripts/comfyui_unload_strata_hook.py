r"""Tracked copy of the ComfyUI prompt hook installed at:
E:\Local-AI\runtimes\comfyui\ComfyUI_windows_portable\ComfyUI\custom_nodes\comfyui_unload_strata\__init__.py
"""

import time
import urllib.request
from server import PromptServer

STRATA_UNLOAD_URL = "http://127.0.0.1:8190/v1/unload"


def _unload_strata_before_prompt(json_data):
    try:
        req = urllib.request.Request(
            STRATA_UNLOAD_URL,
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            if resp.status == 200 and '"unloaded"' in body:
                print("[comfyui_unload_strata] Unloaded Strata before image generation.")
                time.sleep(0.5)
    except Exception:
        pass
    return json_data


PromptServer.instance.add_on_prompt_handler(_unload_strata_before_prompt)
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
