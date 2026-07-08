from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from typing import Any, Protocol

from xcode_agent.commands.base import CommandResult
from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.core.tool_result import ToolResultFactory
from xcode_agent.events.event_bus import EventBus
from xcode_agent.validation.output_validator import OutputValidator


class ExecutableCommand(Protocol):
    name: str
    output_schema: dict[str, Any]
    timeout_seconds: float


CommandHandler = Callable[[ExecutionContext], CommandResult | ToolResult | Any]


class ToolExecutor:
    def __init__(
        self,
        *,
        event_bus: EventBus | None = None,
        output_validator: OutputValidator | None = None,
        result_factory: ToolResultFactory | None = None,
    ) -> None:
        self.event_bus = event_bus
        self.output_validator = output_validator or OutputValidator(event_bus=event_bus)
        self.result_factory = result_factory or ToolResultFactory(event_bus=event_bus)

    def execute(
        self,
        *,
        command: ExecutableCommand,
        handler: CommandHandler,
        context: ExecutionContext,
    ) -> ToolResult:
        self._emit("tool.started", context, {"name": command.name})
        try:
            raw_result = self._call_with_timeout(command, handler, context)
        except TimeoutError:
            self._emit(
                "tool.failed",
                context,
                {
                    "name": command.name,
                    "error_code": "tool.failed",
                    "reason": "timeout",
                },
            )
            return self.result_factory.failure(
                name=command.name,
                error_code="tool.failed",
                error="Tool execution timed out",
                context=context,
                metadata={"failure_reason": "timeout"},
            )
        except Exception as exc:
            self._emit(
                "tool.failed",
                context,
                {
                    "name": command.name,
                    "error_code": "tool.failed",
                    "error": str(exc),
                },
            )
            return self.result_factory.failure(
                name=command.name,
                error_code="tool.failed",
                error=str(exc),
                context=context,
            )

        normalized = self._normalize_result(command.name, raw_result, context)
        if not normalized.ok:
            self._emit(
                "tool.failed",
                context,
                {
                    "name": command.name,
                    "error_code": normalized.metadata.get("error_code", "tool.failed"),
                },
            )
            return self.result_factory.failure(
                name=command.name,
                error_code=str(normalized.metadata.get("error_code", "tool.failed")),
                error=str(normalized.content.get("error", normalized.content)),
                context=context,
                metadata=normalized.metadata,
                content=normalized.content,
            )

        validation = self.output_validator.validate(
            content=normalized.content,
            output_schema=getattr(command, "output_schema", {}),
            context=context,
            name=command.name,
        )
        if not validation.ok:
            return self.result_factory.failure(
                name=command.name,
                error_code=validation.error_code or "validation.failed",
                error=validation.error or "Output validation failed",
                context=context,
            )

        result = self.result_factory.success(
            name=command.name,
            content=normalized.content,
            context=context,
            metadata=normalized.metadata,
        )
        self._emit(
            "tool.succeeded",
            context,
            {"name": command.name, "metadata": result.metadata},
        )
        return result

    def _call_with_timeout(
        self,
        command: ExecutableCommand,
        handler: CommandHandler,
        context: ExecutionContext,
    ) -> CommandResult | ToolResult | Any:
        timeout = getattr(command, "timeout_seconds", 30)
        if timeout <= 0:
            return handler(context)

        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(handler, context)
        try:
            result = future.result(timeout=timeout)
        except TimeoutError:
            future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            raise
        except Exception:
            executor.shutdown(wait=True)
            raise
        executor.shutdown(wait=True)
        return result

    def _normalize_result(
        self,
        name: str,
        result: CommandResult | ToolResult | Any,
        context: ExecutionContext,
    ) -> ToolResult:
        if isinstance(result, ToolResult):
            return ToolResult(
                name=result.name,
                ok=result.ok,
                content=result.content,
                metadata={**result.metadata, "turn_id": context.turn_id},
            )
        if isinstance(result, CommandResult):
            return ToolResult(
                name=name,
                ok=result.ok,
                content=result.content,
                metadata={**result.metadata, "turn_id": context.turn_id},
            )
        return ToolResult(name=name, ok=True, content=result, metadata={"turn_id": context.turn_id})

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
            source="tool_executor",
            payload=payload,
        )
