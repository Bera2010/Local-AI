r"""Open WebUI startup hooks (loaded automatically via PYTHONPATH=E:\Local-AI\scripts\ow_hooks).

1. ComfyUI GPU switcher: wraps `open_webui.utils.images.comfyui.queue_prompt` so Open WebUI
   automatically calls Strata `POST http://127.0.0.1:8190/v1/unload` before ComfyUI image tasks.
2. In-process Edge-TTS: wraps `open_webui.routers.audio` when `audio.tts.openai.api_base_url == "edge://local"`
   to synthesize natural Vietnamese/English speech via `edge-tts` with 0 VRAM and no extra server port.
"""

import asyncio
import importlib.abc
import importlib.machinery
import io
import sys

COMFY_MOD = "open_webui.utils.images.comfyui"
AUDIO_MOD = "open_webui.routers.audio"
STRATA_UNLOAD_URL = "http://127.0.0.1:8190/v1/unload"
EDGE_LOCAL_URL = "edge://local"

EDGE_VOICES = {
    "vi-VN-HoaiMyNeural": "Hoài My (Tiếng Việt - Nữ)",
    "vi-VN-NamMinhNeural": "Nam Minh (Tiếng Việt - Nam)",
    "en-US-AriaNeural": "Aria (English - Female)",
    "en-US-GuyNeural": "Guy (English - Male)",
}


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


def _patch_audio_module(mod):
    if getattr(mod, "_edge_tts_patched", False):
        return
    orig_tts_openai = getattr(mod, "_tts_openai", None)
    orig_get_voices = getattr(mod, "get_available_voices", None)
    tts_engines = getattr(mod, "_TTS_ENGINES", None)
    if orig_tts_openai is None or not isinstance(tts_engines, dict):
        return

    async def _tts_openai_or_edge(request, payload, file_path, file_body_path, user):
        base_url = str(await mod.Config.get("audio.tts.openai.api_base_url") or "").strip()
        if base_url.lower() != EDGE_LOCAL_URL:
            return await orig_tts_openai(request, payload, file_path, file_body_path, user)

        import edge_tts
        from fastapi import HTTPException
        from fastapi.responses import FileResponse

        text = str(payload.get("input") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Empty TTS input text")

        voice = str(payload.get("voice") or await mod.Config.get("audio.tts.voice") or "vi-VN-HoaiMyNeural").strip()
        if voice not in EDGE_VOICES and not voice.endswith("Neural"):
            voice = "vi-VN-HoaiMyNeural"

        audio_bytes = b""
        last_err = None
        try:
            async def _synth_edge() -> bytes:
                comm = edge_tts.Communicate(text, voice=voice)
                buf = io.BytesIO()
                async for chunk in comm.stream():
                    if chunk.get("type") == "audio":
                        buf.write(chunk["data"])
                return buf.getvalue()

            audio_bytes = await asyncio.wait_for(_synth_edge(), timeout=4.0)
        except Exception as exc:
            last_err = exc
            mod.log.warning("[ow_hooks] Edge-TTS fast attempt failed (%s), switching to gTTS.", exc)

        if not audio_bytes:
            # Fast fallback via gTTS (0 VRAM, ~1s) if Microsoft Edge WebSocket drops or stalls
            try:
                from gtts import gTTS

                lang = "en" if voice.lower().startswith("en-") else "vi"

                def _synth_gtts() -> bytes:
                    out = io.BytesIO()
                    gTTS(text=text, lang=lang).write_to_fp(out)
                    return out.getvalue()

                audio_bytes = await asyncio.to_thread(_synth_gtts)
                mod.log.info("[ow_hooks] Synthesized via gTTS (%s) fallback.", lang)
            except Exception as exc:
                raise HTTPException(status_code=502, detail=f"TTS failed: {last_err or exc}")

        await mod._write_tts_cache(file_path, audio_bytes, file_body_path, payload)
        return FileResponse(file_path, media_type="audio/mpeg")

    mod._tts_openai = _tts_openai_or_edge
    tts_engines["openai"] = _tts_openai_or_edge

    if orig_get_voices is not None:
        async def _get_voices_with_edge(request):
            engine = await mod.Config.get("audio.tts.engine")
            base_url = str(await mod.Config.get("audio.tts.openai.api_base_url") or "").strip()
            if engine == "openai" and base_url.lower() == EDGE_LOCAL_URL:
                return dict(EDGE_VOICES)
            return await orig_get_voices(request)

        mod.get_available_voices = _get_voices_with_edge

    mod._edge_tts_patched = True


_PATCHERS = {
    COMFY_MOD: _patch_comfyui_module,
    AUDIO_MOD: _patch_audio_module,
}


class _PatchingLoader(importlib.abc.Loader):
    def __init__(self, orig_loader, patcher):
        self._orig = orig_loader
        self._patcher = patcher

    def create_module(self, spec):
        if hasattr(self._orig, "create_module"):
            return self._orig.create_module(spec)
        return None

    def exec_module(self, module):
        self._orig.exec_module(module)
        self._patcher(module)


class _PostImportHook(importlib.abc.MetaPathFinder):
    def __init__(self):
        self._in_progress = set()

    def find_spec(self, fullname, path, target=None):
        patcher = _PATCHERS.get(fullname)
        if patcher is None or fullname in self._in_progress:
            return None
        self._in_progress.add(fullname)
        try:
            spec = importlib.machinery.PathFinder.find_spec(fullname, path)
            if spec and spec.loader:
                spec.loader = _PatchingLoader(spec.loader, patcher)
            return spec
        finally:
            self._in_progress.discard(fullname)


for _name, _fn in _PATCHERS.items():
    if _name in sys.modules:
        _fn(sys.modules[_name])

sys.meta_path.insert(0, _PostImportHook())
