"""
title: Local RTX 5070 GPU Switcher (ComfyUI <-> Strata)
author: Local AI Studio
version: 0.1.0
description: Automatically frees ComfyUI VRAM before chatting with Strata Qwen4, and exposes an unload helper for 12 GB GPUs.
"""

import httpx
from pydantic import BaseModel, Field


class Filter:
    class Valves(BaseModel):
        comfyui_url: str = Field(default="http://127.0.0.1:8188")
        strata_url: str = Field(default="http://127.0.0.1:8190")
        free_comfyui_before_chat: bool = Field(default=True)

    def __init__(self):
        self.valves = self.Valves()

    def inlet(self, body: dict, __user__: dict | None = None) -> dict:
        if self.valves.free_comfyui_before_chat:
            try:
                httpx.post(
                    f"{self.valves.comfyui_url.rstrip('/')}/free",
                    json={"unload_models": True, "free_memory": True},
                    timeout=3.0,
                )
            except Exception:
                pass
        return body
