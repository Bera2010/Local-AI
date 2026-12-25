from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol


@dataclass
class JobRequest:
    job_id: str
    task_type: str
    model_id: str
    prompt: str
    negative_prompt: str
    width: int
    height: int
    steps: int
    cfg: float
    seed: int
    input_path: Path | None = None


@dataclass
class InferenceResult:
    output_path: Path
    comfy_prompt_id: str | None = None


class JobCancelledError(Exception):
    pass


class InferenceBackend(Protocol):
    def generate(
        self,
        job: JobRequest,
        output_path: Path,
        on_progress: Callable[[int], None],
        is_cancelled: Callable[[], bool],
        on_prompt_id: Callable[[str], None] | None = None,
    ) -> InferenceResult: ...

    def interrupt(self) -> None: ...

    def free_vram(self) -> None: ...
