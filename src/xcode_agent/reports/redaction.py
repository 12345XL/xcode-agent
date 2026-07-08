from __future__ import annotations

import re
from typing import Any

SENSITIVE_KEYWORDS = (
    "api_key",
    "apikey",
    "authorization",
    "bearer",
    "password",
    "secret",
    "token",
)

SAFE_KEYS = {"secret_redaction_status"}

SECRET_PATTERNS = (
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE),
    re.compile(r"sk-[A-Za-z0-9]{12,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{12,}"),
)

REDACTED = "[REDACTED]"


def redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, child in value.items():
            key_text = str(key)
            if _is_sensitive_key(key_text):
                redacted[key_text] = REDACTED
            else:
                redacted[key_text] = redact_value(child)
        return redacted
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value


def redact_text(value: str) -> str:
    lines = []
    for line in value.splitlines():
        prefix = line.split("=", 1)[0].split(":", 1)[0].strip().lower().replace("-", "_")
        if prefix and _is_sensitive_key(prefix):
            separator = "=" if "=" in line else ":"
            lines.append(f"{line.split(separator, 1)[0]}{separator} {REDACTED}")
        else:
            lines.append(_redact_string(line))
    return "\n".join(lines)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    if lowered in SAFE_KEYS:
        return False
    return any(keyword in lowered for keyword in SENSITIVE_KEYWORDS)


def _redact_string(value: str) -> str:
    redacted = value
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub(REDACTED, redacted)
    return redacted
