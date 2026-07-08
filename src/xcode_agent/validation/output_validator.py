from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from xcode_agent.core.errors import ToolValidationError
from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.events.event_bus import EventBus
from xcode_agent.tools.schema import validate_schema


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    error: str | None = None
    error_code: str | None = None


class OutputValidator:
    def __init__(self, event_bus: EventBus | None = None) -> None:
        self.event_bus = event_bus

    def validate(
        self,
        *,
        content: Any,
        output_schema: dict[str, Any],
        context: ExecutionContext,
        name: str,
    ) -> ValidationResult:
        self._emit("validation.started", context, {"name": name})
        try:
            validate_schema(content, output_schema)
        except ToolValidationError as exc:
            self._emit(
                "validation.failed",
                context,
                {"name": name, "error": str(exc), "error_code": "validation.failed"},
            )
            return ValidationResult(ok=False, error=str(exc), error_code="validation.failed")
        self._emit("validation.succeeded", context, {"name": name})
        return ValidationResult(ok=True)

    def _emit(
        self,
        event_type: str,
        context: ExecutionContext,
        payload: dict[str, object],
    ) -> None:
        if self.event_bus is None:
            return
        self.event_bus.emit(
            event_type,
            turn_id=context.turn_id,
            source="output_validator",
            payload=payload,
        )
