from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.workspace.workspace import Workspace


@dataclass(frozen=True)
class ToolContext:
    workspace: Workspace | None = None


@dataclass(frozen=True)
class ToolMetadata:
    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    risk_level: RiskLevel = RiskLevel.LOW
    is_read_only: bool = True
    is_concurrency_safe: bool = True
    is_destructive: bool = False
    requires_workspace: bool = True
    timeout_seconds: int = 30
    result_size_limit: int = 60_000
    search_hint: str = ""


class Tool(ABC):
    metadata: ToolMetadata

    @property
    def name(self) -> str:
        return self.metadata.name

    @property
    def risk_level(self) -> RiskLevel:
        return self.metadata.risk_level

    @property
    def is_read_only(self) -> bool:
        return self.metadata.is_read_only

    @property
    def is_destructive(self) -> bool:
        return self.metadata.is_destructive

    def validate_input(self, arguments: dict[str, Any]) -> None:
        """Tool-specific validation hook. Default accepts any dict."""
        return None

    @abstractmethod
    def call(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        raise NotImplementedError

    def map_result_for_model(self, result: ToolResult) -> Any:
        return result.content

    def render_for_user(self, result: ToolResult) -> str:
        return str(result.content)
