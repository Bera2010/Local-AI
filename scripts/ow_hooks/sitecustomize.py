r"""Open WebUI startup hook (loaded automatically via PYTHONPATH=E:\Local-AI\scripts\ow_hooks).

Wraps `open_webui.utils.images.comfyui.queue_prompt` so Open WebUI automatically calls
Strata `POST http://127.0.0.1:8190/v1/unload` before sending any generation prompt to ComfyUI.
Works even if ComfyUI was started externally without the `comfyui_unload_strata` custom node.
"""

import asyncio
import importlib.abc
import importlib.machinery
import sys

TARGET_MOD = "open_webui.utils.images.comfyui"
STRATA_UNLOAD_URL = "http://127.0.0.1:8190/v1/unload"


def _patch_comfyui_module(mod):
    if getattr(mod, "_strata_unload_patched", False):
        return
    orig_queue_prompt = getattr(mod, "queue_prompt", None)
    if orig_queue_prompt is None:
        return

    import aiohttp

    async def queue_prompt_with_strata_unload(prompt, client_id, base_url, api_key):
        try:
            session = await mod.get_session()
            async with session.post(
                STRATA_UNLOAD_URL,
                json={},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                body = await resp.text()
                if resp.status == 200 and '"unloaded"' in body:
                    mod.log.info("[ow_hooks] Unloaded Strata before ComfyUI queue_prompt.")
                    await asyncio.sleep(0.5)
        except Exception:
            pass
        return await orig_queue_prompt(prompt, client_id, base_url, api_key)

    mod.queue_prompt = queue_prompt_with_strata_unload
    mod._strata_unload_patched = True


class _PatchingLoader(importlib.abc.Loader):
    def __init__(self, orig_loader):
        self._orig = orig_loader

    def create_module(self, spec):
        if hasattr(self._orig, "create_module"):
            return self._orig.create_module(spec)
        return None

    def exec_module(self, module):
        self._orig.exec_module(module)
        _patch_comfyui_module(module)


class _PostImportHook(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname != TARGET_MOD:
            return None
        if self in sys.meta_path:
            sys.meta_path.remove(self)
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec and spec.loader:
            spec.loader = _PatchingLoader(spec.loader)
        return spec


if TARGET_MOD in sys.modules:
    _patch_comfyui_module(sys.modules[TARGET_MOD])
else:
    sys.meta_path.insert(0, _PostImportHook())
