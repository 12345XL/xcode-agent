from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from xcode_agent.core.event_stream import EventStream
from xcode_agent.policy.decision import RiskLevel


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    content: Any
    metadata: dict[str, Any] = field(default_factory=dict)


class Command(ABC):
    name: str
    description: str
    requires_workspace: bool = False
    risk_level: RiskLevel = RiskLevel.LOW
    is_destructive: bool = False
    path_fields: tuple[str, ...] = ()
    input_schema: dict[str, Any] = {}
    output_schema: dict[str, Any] = {}
    timeout_seconds: float = 30

    @abstractmethod
    def execute(self, event_stream: EventStream | None = None, **kwargs: Any) -> CommandResult:
        raise NotImplementedError

    def run(self, **kwargs: Any) -> CommandResult:
        return self.execute(**kwargs)
