from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from .ids import new_id

EventLevel = Literal["debug", "info", "warning", "error"]


@dataclass(frozen=True)
class RuntimeEvent:
    event_type: str
    payload: dict[str, Any] = field(default_factory=dict)
    level: EventLevel = "info"
    session_id: str | None = None
    trace_id: str | None = None
    turn_id: str | None = None
    tool_call_id: str | None = None
    agent_id: str = "orchestrator"
    event_id: str = field(default_factory=lambda: new_id("evt"))
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuntimeEvent:
        return cls(**data)
