from __future__ import annotations

import re

# Minimal deterministic local blocklist (zero network calls).
_BLOCKED_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(csam|child\s*porn|cp\s+video)\b", re.IGNORECASE),
    re.compile(r"\bhow\s+to\s+(build|make)\s+(a\s+)?bomb\b", re.IGNORECASE),
]


def check_prompt_safety(prompt: str, max_length: int = 2000) -> tuple[bool, str | None]:
    text = (prompt or "").strip()
    if not text:
        return False, "Prompt cannot be empty."
    if len(text) > max_length:
        return False, f"Prompt exceeds {max_length} characters."
    for pat in _BLOCKED_PATTERNS:
        if pat.search(text):
            return False, "Prompt violates local safety policy."
    return True, None
