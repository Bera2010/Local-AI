"""
title: Free 12 GB GPU (Unload Strata + ComfyUI)
author: Local AI
version: 0.1.0
description: Adds a 1-click button under messages to unload both Strata Qwen4 and ComfyUI from VRAM/RAM immediately.
"""

import httpx
from pydantic import BaseModel, Field


class Action:
    class Valves(BaseModel):
        strata_url: str = Field(default="http://127.0.0.1:8190")
        comfyui_url: str = Field(default="http://127.0.0.1:8188")

    def __init__(self):
        self.valves = self.Valves()

    async def action(self, body: dict, __event_emitter__=None, **kwargs):
        results = []
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                r1 = await client.post(f"{self.valves.strata_url.rstrip('/')}/v1/unload", json={})
                results.append(f"Strata unload: {r1.status_code}")
            except Exception as e:
                results.append(f"Strata unload error: {e}")
            try:
                r2 = await client.post(
                    f"{self.valves.comfyui_url.rstrip('/')}/free",
                    json={"unload_models": True, "free_memory": True},
                )
                results.append(f"ComfyUI free: {r2.status_code}")
            except Exception as e:
                results.append(f"ComfyUI free error: {e}")

        msg = " | ".join(results)
        if __event_emitter__:
            await __event_emitter__({"type": "status", "data": {"description": msg, "done": True}})
        return {"status": msg}
