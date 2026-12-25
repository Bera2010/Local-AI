from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any, Callable

import httpx

from app.config import Settings, get_settings
from app.worker.backends.base import InferenceResult, JobCancelledError, JobRequest


class ComfyUIBackend:
    """Loopback-only ComfyUI 0.50.0 client for Qwen-Image 2.1 (native TextEncodeQwenImage21)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.comfyui_url.rstrip("/")
        self.client_id = f"studio-{uuid.uuid4().hex[:8]}"

    def _build_workflow(self, job: JobRequest) -> dict[str, Any]:
        unet_name = (
            "qwen_image_2.1_int8_convrot.safetensors"
            if "base" in job.model_id
            else "qwen_image_2.1_turbo_int8_convrot.safetensors"
        )
        resolution = max(256, min(2048, (max(job.width, job.height) // 32) * 32))
        # Exact node signatures verified against ComfyUI 0.50.0
        # comfy_extras/nodes_qwen.py (TextEncodeQwenImage21 + QwenImage21Cache).
        encode_inputs: dict[str, Any] = {
            "clip": ["3", 0],
            "prompt": job.prompt,
            "negative_prompt": job.negative_prompt,
            "resolution": resolution,
        }
        workflow: dict[str, Any] = {
            "1": {
                "class_type": "UNETLoader",
                "inputs": {"unet_name": unet_name, "weight_dtype": "default"},
            },
            "2": {
                "class_type": "QwenImage21Cache",
                "inputs": {"model": ["1", 0], "device": "auto", "dtype": "int8"},
            },
            "3": {
                "class_type": "CLIPLoader",
                "inputs": {
                    "clip_name": "qwen3vl_8b_int8_convrot.safetensors",
                    "type": "qwen_image",
                    "device": "default",
                },
            },
            "4": {
                "class_type": "VAELoader",
                "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"},
            },
            "5": {
                "class_type": "TextEncodeQwenImage21",
                "inputs": encode_inputs,
            },
            "6": {
                "class_type": "KSampler",
                "inputs": {
                    "model": ["2", 0],
                    "seed": job.seed,
                    "steps": job.steps,
                    "cfg": job.cfg,
                    "sampler_name": "euler",
                    "scheduler": "simple",
                    "positive": ["5", 0],
                    "negative": ["5", 1],
                    "latent_image": ["5", 2],
                    "denoise": 1.0,
                },
            },
            "7": {
                "class_type": "VAEDecode",
                "inputs": {"samples": ["6", 0], "vae": ["4", 0]},
            },
            "8": {
                "class_type": "SaveImage",
                "inputs": {"images": ["7", 0], "filename_prefix": f"studio_{job.job_id}"},
            },
        }
        if job.task_type == "img2img" and job.input_path is not None:
            encode_inputs["vae"] = ["4", 0]
            encode_inputs["images"] = {"image_1": ["9", 0]}
            workflow["9"] = {
                "class_type": "LoadImage",
                "inputs": {"image": str(job.input_path)},
            }
        return workflow

    def generate(
        self,
        job: JobRequest,
        output_path: Path,
        on_progress: Callable[[int], None],
        is_cancelled: Callable[[], bool],
        on_prompt_id: Callable[[str], None] | None = None,
    ) -> InferenceResult:
        workflow = self._build_workflow(job)
        with httpx.Client(base_url=self.base_url, timeout=30.0) as client:
            resp = client.post("/prompt", json={"prompt": workflow, "client_id": self.client_id})
            resp.raise_for_status()
            prompt_id = resp.json()["prompt_id"]
            if on_prompt_id:
                on_prompt_id(prompt_id)

            deadline = time.monotonic() + 600.0
            pct = 5
            while time.monotonic() < deadline:
                if is_cancelled():
                    self.interrupt()
                    self._clear_history(client, prompt_id)
                    raise JobCancelledError(f"Cancelled ComfyUI prompt {prompt_id}")

                hist_resp = client.get(f"/history/{prompt_id}")
                if hist_resp.status_code == 200:
                    hist = hist_resp.json()
                    if prompt_id in hist:
                        entry = hist[prompt_id]
                        status_info = entry.get("status", {})
                        if status_info.get("status_str") == "error":
                            self._clear_history(client, prompt_id)
                            raise RuntimeError(f"ComfyUI execution error: {status_info}")
                        outputs = entry.get("outputs", {})
                        img_info = self._extract_first_image(outputs)
                        if img_info:
                            self._download_image(client, img_info, output_path)
                            self._scrub_comfy_output(img_info)
                            self._clear_history(client, prompt_id)
                            on_progress(100)
                            return InferenceResult(output_path=output_path, comfy_prompt_id=prompt_id)

                pct = min(90, pct + 3)
                on_progress(pct)
                time.sleep(1.5)

            self.interrupt()
            raise TimeoutError(f"ComfyUI prompt {prompt_id} timed out.")

    def _extract_first_image(self, outputs: dict[str, Any]) -> dict[str, str] | None:
        for node_out in outputs.values():
            imgs = node_out.get("images") or []
            if imgs:
                return imgs[0]
        return None

    def _download_image(self, client: httpx.Client, info: dict[str, str], output_path: Path) -> None:
        params = {
            "filename": info["filename"],
            "subfolder": info.get("subfolder", ""),
            "type": info.get("type", "output"),
        }
        r = client.get("/view", params=params)
        r.raise_for_status()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(r.content)

    def _scrub_comfy_output(self, info: dict[str, str]) -> None:
        comfy_out = self.settings.comfyui_portable_dir / "ComfyUI" / "output"
        subfolder = info.get("subfolder", "")
        target = comfy_out / subfolder / info["filename"] if subfolder else comfy_out / info["filename"]
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass

    def _clear_history(self, client: httpx.Client, prompt_id: str) -> None:
        try:
            client.post("/history", json={"delete": [prompt_id]})
        except Exception:
            pass

    def interrupt(self) -> None:
        try:
            with httpx.Client(base_url=self.base_url, timeout=5.0) as client:
                client.post("/interrupt")
        except Exception:
            pass

    def free_vram(self) -> None:
        try:
            with httpx.Client(base_url=self.base_url, timeout=10.0) as client:
                client.post("/free", json={"unload_models": True, "free_memory": True})
        except Exception:
            pass
