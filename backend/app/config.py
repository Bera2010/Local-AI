from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    runtime_mode: Literal["dev", "lan"] = "dev"
    inference_backend: Literal["mock", "comfyui"] = "mock"

    studio_host: str = "127.0.0.1"
    studio_port: int = 8000
    lan_ip: str = "192.168.1.192"
    allowed_hosts: str = "127.0.0.1,localhost,192.168.1.192"

    comfyui_url: str = "http://127.0.0.1:8188"
    comfyui_portable_dir: Path = PROJECT_ROOT / "runtimes" / "comfyui" / "ComfyUI_windows_portable"

    data_dir: Path = PROJECT_ROOT / "data"
    models_dir: Path = PROJECT_ROOT / "models"
    frontend_dist_dir: Path = PROJECT_ROOT / "frontend" / "dist"
    workflows_dir: Path = PROJECT_ROOT / "workflows"

    enable_phase2_edit: bool = False
    enable_phase3_video: bool = False
    enable_chat_phase15: bool = False
    chat_backend_url: str = "http://127.0.0.1:8190"

    cookie_secure: bool = False
    session_ttl_hours: int = 24
    csrf_secret: str = Field(default_factory=lambda: secrets.token_hex(32))

    max_queue_depth: int = 10
    daily_job_quota: int = 50
    retention_hours: int = 48
    max_upload_mb: int = 12
    min_free_disk_gb: float = 20.0
    worker_poll_interval_sec: float = 1.0
    worker_idle_unload_sec: int = 600

    @field_validator("comfyui_url", "chat_backend_url")
    @classmethod
    def _enforce_loopback(cls, v: str) -> str:
        lower = v.lower()
        if not (lower.startswith("http://127.0.0.1:") or lower.startswith("http://localhost:")):
            raise ValueError(f"Backend URL must be loopback-only: {v}")
        return v.rstrip("/")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "studio.db"

    @property
    def storage_dir(self) -> Path:
        return self.data_dir / "storage"

    @property
    def outputs_dir(self) -> Path:
        return self.storage_dir / "outputs"

    @property
    def thumbs_dir(self) -> Path:
        return self.storage_dir / "thumbs"

    @property
    def inputs_dir(self) -> Path:
        return self.storage_dir / "inputs"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def allowed_host_set(self) -> set[str]:
        return {h.strip().lower() for h in self.allowed_hosts.split(",") if h.strip()}

    def ensure_dirs(self) -> None:
        for d in (
            self.data_dir,
            self.outputs_dir,
            self.thumbs_dir,
            self.inputs_dir,
            self.logs_dir,
            self.backups_dir,
            self.models_dir / "diffusion_models",
            self.models_dir / "text_encoders",
            self.models_dir / "vae",
            self.workflows_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
