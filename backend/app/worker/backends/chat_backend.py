from __future__ import annotations

import json
from typing import Iterator, Protocol

import httpx

from app.config import Settings, get_settings
from app.telemetry import get_ram_stats

MIN_START_RAM_GIB = 2.0
STOP_RAM_GIB = 0.4
STOP_COMMIT_GIB = 0.3


def check_chat_memory_gate(starting: bool = True) -> tuple[bool, str | None]:
    ram = get_ram_stats()
    free_ram = ram.get("free_gib")
    free_commit = ram.get("commit_free_gib")
    if free_ram is not None:
        if starting and free_ram < MIN_START_RAM_GIB:
            return False, f"Insufficient free RAM to start chat ({free_ram} GiB < {MIN_START_RAM_GIB} GiB)."
        if not starting and free_ram < STOP_RAM_GIB:
            return False, f"Low RAM watchdog triggered ({free_ram} GiB < {STOP_RAM_GIB} GiB)."
    # Windows dynamically grows its pagefile when needed, so only block on commit
    # when commit is critically low AND physical RAM is also tight.
    if (
        free_commit is not None
        and free_commit < STOP_COMMIT_GIB
        and (free_ram is None or free_ram < 6.0)
    ):
        return False, f"Low Windows commit headroom ({free_commit} GiB < {STOP_COMMIT_GIB} GiB)."
    return True, None


class ChatBackend(Protocol):
    name: str

    def reply(self, messages: list[dict[str, str]], reasoning: bool = False) -> str: ...

    def stream_reply(self, messages: list[dict[str, str]], reasoning: bool = False) -> Iterator[tuple[str, str]]: ...


class MockChatBackend:
    name = "mock"

    def is_loaded(self) -> bool:
        return True

    def unload(self) -> bool:
        return True

    def reply(self, messages: list[dict[str, str]], reasoning: bool = False) -> str:
        last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        mode = "XHigh reasoning" if reasoning else "standard"
        return (
            f"[MOCK CHAT — Qwen4-35B-A3B placeholder ({mode})]\n"
            f"Received: {last_user[:200]}\n"
            "Enable ENABLE_CHAT_PHASE15=true with Strata on 127.0.0.1:8190 for real replies."
        )

    def stream_reply(self, messages: list[dict[str, str]], reasoning: bool = False) -> Iterator[tuple[str, str]]:
        if reasoning:
            yield ("reasoning", "Thinking through the request in mock XHigh mode... ")
        full = self.reply(messages, reasoning=reasoning)
        for token in full.split(" "):
            yield ("content", token + " ")


class StrataChatBackend:
    """OpenAI-compatible client for loopback Strata server (Qwen4-35B-A3B UD-IQ4_XS)."""

    name = "strata"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.chat_backend_url.rstrip("/")

    def _payload(self, messages: list[dict[str, str]], reasoning: bool, stream: bool) -> dict:
        return {
            "model": "qwen4-35b-a3b-ud-iq4_xs",
            "messages": messages,
            "temperature": 0.6 if reasoning else 0.7,
            "reasoning_effort": "xhigh" if reasoning else "low",
            "stream": stream,
        }

    def is_loaded(self) -> bool:
        try:
            with httpx.Client(base_url=self.base_url, timeout=3.0) as client:
                r = client.get("/v1/models")
                if r.status_code != 200:
                    return False
                data = r.json().get("data") or []
                return any((m.get("status") or {}).get("value") == "loaded" for m in data)
        except Exception:
            return False

    def unload(self) -> bool:
        try:
            with httpx.Client(base_url=self.base_url, timeout=15.0) as client:
                r = client.post("/v1/unload", json={})
                return r.status_code == 200
        except Exception:
            return False

    def reply(self, messages: list[dict[str, str]], reasoning: bool = False) -> str:
        payload = self._payload(messages, reasoning=reasoning, stream=False)
        with httpx.Client(base_url=self.base_url, timeout=300.0) as client:
            resp = client.post("/v1/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
        return data["choices"][0]["message"]["content"]

    def stream_reply(self, messages: list[dict[str, str]], reasoning: bool = False) -> Iterator[tuple[str, str]]:
        payload = self._payload(messages, reasoning=reasoning, stream=True)
        with httpx.Client(base_url=self.base_url, timeout=300.0) as client:
            with client.stream("POST", "/v1/chat/completions", json=payload) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    try:
                        chunk = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    rc = delta.get("reasoning_content")
                    if rc:
                        yield ("reasoning", rc)
                    text = delta.get("content")
                    if text:
                        yield ("content", text)


def build_chat_backend(settings: Settings | None = None) -> ChatBackend:
    cfg = settings or get_settings()
    if cfg.enable_chat_phase15:
        return StrataChatBackend(cfg)
    return MockChatBackend()
