from __future__ import annotations

from typing import Any

from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.events.event_bus import EventBus


class ToolResultFactory:
    def __init__(self, event_bus: EventBus | None = None) -> None:
        self.event_bus = event_bus

    def success(
        self,
        *,
        name: str,
        content: Any,
        context: ExecutionContext,
        metadata: dict[str, Any] | None = None,
    ) -> ToolResult:
        result_metadata = {**(metadata or {}), "turn_id": context.turn_id}
        result = ToolResult(name=name, ok=True, content=content, metadata=result_metadata)
        self._emit_result_created(result, context)
        return result

    def failure(
        self,
        *,
        name: str,
        error_code: str,
        error: str,
        context: ExecutionContext,
        metadata: dict[str, Any] | None = None,
        content: Any | None = None,
    ) -> ToolResult:
        result_metadata = {
            **(metadata or {}),
            "turn_id": context.turn_id,
            "error_code": error_code,
            "reason": error_code,
        }
        result = ToolResult(
            name=name,
            ok=False,
            content=content if content is not None else {"error": error, "reason": error_code},
            metadata=result_metadata,
        )
        self._emit_result_created(result, context)
        return result

    def _emit_result_created(self, result: ToolResult, context: ExecutionContext) -> None:
        if self.event_bus is None:
            return
        self.event_bus.emit(
            "result.created",
            turn_id=context.turn_id,
            source="tool_result_factory",
            payload={
                "name": result.name,
                "ok": result.ok,
                "metadata": result.metadata,
            },
        )
