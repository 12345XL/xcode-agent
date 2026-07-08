from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExternalToolPolicy:
    allow_external_tools: bool = False
    allowed_tools: list[str] = field(default_factory=list)
    require_approval: bool = True
    allow_network: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def allows(self, command_name: str) -> bool:
        return self.allow_external_tools and command_name in self.allowed_tools

