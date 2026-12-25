from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw

from app.worker.backends.base import InferenceResult, JobCancelledError, JobRequest


class MockInferenceBackend:
    """Deterministic watermarked synthetic image generator for Phase 1 testing."""

    def __init__(self, step_delay_sec: float = 0.25) -> None:
        self.step_delay_sec = step_delay_sec

    def generate(
        self,
        job: JobRequest,
        output_path: Path,
        on_progress: Callable[[int], None],
        is_cancelled: Callable[[], bool],
        on_prompt_id: Callable[[str], None] | None = None,
    ) -> InferenceResult:
        steps = max(1, min(job.steps, 8))
        for i in range(steps):
            if is_cancelled():
                raise JobCancelledError("Cancelled during mock generation.")
            time.sleep(self.step_delay_sec)
            on_progress(int(((i + 1) / steps) * 95))

        if is_cancelled():
            raise JobCancelledError("Cancelled before saving mock image.")

        digest = hashlib.sha256(f"{job.prompt}:{job.seed}".encode("utf-8")).digest()
        c1 = (digest[0], digest[1], digest[2])
        c2 = (digest[3], digest[4], digest[5])

        w, h = min(job.width, 1024), min(job.height, 1024)
        img = Image.new("RGB", (w, h))
        draw = ImageDraw.Draw(img)
        for y in range(h):
            t = y / max(1, h - 1)
            r = int(c1[0] * (1 - t) + c2[0] * t)
            g = int(c1[1] * (1 - t) + c2[1] * t)
            b = int(c1[2] * (1 - t) + c2[2] * t)
            draw.line([(0, y), (w, y)], fill=(r, g, b))

        # Subtle card overlay
        pad = max(24, w // 24)
        draw.rectangle([pad, pad, w - pad, h - pad], outline=(255, 255, 255), width=2)
        draw.rectangle([pad + 12, pad + 12, w - pad - 12, pad + 140], fill=(15, 23, 42))

        snippet = (job.prompt[:64] + "...") if len(job.prompt) > 64 else job.prompt
        draw.text((pad + 24, pad + 26), "MOCK MODE — Local AI Studio", fill=(248, 250, 252))
        draw.text((pad + 24, pad + 56), f"Job: {job.job_id} | Model: {job.model_id}", fill=(148, 163, 184))
        draw.text((pad + 24, pad + 82), f"{job.width}x{job.height} | steps={job.steps} | seed={job.seed}", fill=(148, 163, 184))
        draw.text((pad + 24, pad + 108), f"Prompt: {snippet}", fill=(226, 232, 240))

        output_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(output_path, format="PNG")
        on_progress(100)
        return InferenceResult(output_path=output_path, comfy_prompt_id=None)

    def interrupt(self) -> None:
        return None

    def free_vram(self) -> None:
        return None
