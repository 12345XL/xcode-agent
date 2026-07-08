from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from xcode_agent.agent.tool_result_compressor import compress_tool_result
from xcode_agent.core.ids import new_id
from xcode_agent.core.runtime_types import ToolResult


@dataclass(frozen=True)
class AgentObservation:
    observation_id: str
    action_id: str
    status: Literal["ok", "error"]
    summary: str
    tool_result: ToolResult | None = None
    error_code: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_tool_result(cls, action_id: str, result: ToolResult) -> AgentObservation:
        error_code = result.metadata.get("error_code")
        return cls(
            observation_id=new_id("obs"),
            action_id=action_id,
            status="ok" if result.ok else "error",
            summary=summarize_tool_result(result),
            tool_result=result,
            error_code=str(error_code) if error_code else None,
            metadata={"tool_name": result.name, "turn_id": result.metadata.get("turn_id")},
        )

    @classmethod
    def error(cls, action_id: str, *, error_code: str, summary: str) -> AgentObservation:
        return cls(
            observation_id=new_id("obs"),
            action_id=action_id,
            status="error",
            summary=summary,
            error_code=error_code,
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.tool_result is not None:
            data["tool_result"] = {
                "name": self.tool_result.name,
                "ok": self.tool_result.ok,
                "content": self.tool_result.content,
                "metadata": self.tool_result.metadata,
            }
        return data


def summarize_tool_result(result: ToolResult, max_chars: int = 48_000) -> str:
    return compress_tool_result(result, max_chars=max_chars)
