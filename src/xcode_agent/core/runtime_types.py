from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    tool_call_id: str | None = None
    turn_id: str | None = None


@dataclass(frozen=True)
class ToolResult:
    name: str
    ok: bool
    content: Any
    metadata: dict[str, Any] = field(default_factory=dict)
