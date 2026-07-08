from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.errors import CommandNotFoundError, ToolValidationError
from xcode_agent.core.execution_context import ExecutionContext, PermissionState
from xcode_agent.core.ids import new_id
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.core.tool_executor import ToolExecutor
from xcode_agent.core.tool_result import ToolResultFactory
from xcode_agent.events.event_bus import EventBus
from xcode_agent.permissions.pipeline import PermissionPipeline
from xcode_agent.tools.schema import validate_schema


class SessionRuntime:
    def __init__(
        self,
        registry: CommandRegistry,
        *,
        event_bus: EventBus | None = None,
        permission_pipeline: PermissionPipeline | None = None,
        tool_executor: ToolExecutor | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.registry = registry
        self.event_bus = event_bus or EventBus()
        self.permission_pipeline = permission_pipeline or PermissionPipeline(
            event_bus=self.event_bus
        )
        self.tool_executor = tool_executor or ToolExecutor(event_bus=self.event_bus)
        self.result_factory = ToolResultFactory(event_bus=self.event_bus)
        self.env = env or os.environ

    def run(
        self,
        command_name: str,
        user_input: dict[str, Any] | None = None,
        *,
        workspace: str | Path | None = None,
        cwd: str | Path | None = None,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ToolResult:
        context = ExecutionContext(
            turn_id=new_id("turn"),
            session_id=session_id,
            command_name=command_name,
            workspace=Path(workspace) if workspace is not None else None,
            cwd=Path(cwd) if cwd is not None else None,
            user_input=user_input or {},
            env=self.env,
            permissions=PermissionState(),
            metadata=metadata or {},
        )
        self._emit("session.started", context, {"command": command_name})
        self._emit(
            "command.received",
            context,
            {"command": command_name, "arguments": context.user_input},
        )

        try:
            command = self.registry.resolve(command_name)
        except CommandNotFoundError as exc:
            self._emit("command.not_found", context, {"command": command_name})
            result = self.result_factory.failure(
                name=command_name,
                error_code="command.not_found",
                error=str(exc),
                context=context,
            )
            self._emit_session_finished(context, result)
            return result

        self._emit(
            "command.resolved",
            context,
            {"command": command.name, "risk_level": command.risk_level.value},
            source="command.registry",
        )

        try:
            validate_schema(_schema_input(context.user_input), command.input_schema)
        except ToolValidationError as exc:
            self._emit(
                "command.validation_failed",
                context,
                {
                    "command": command.name,
                    "error_code": "validation.input_failed",
                    "error": str(exc),
                },
            )
            result = self.result_factory.failure(
                name=command.name,
                error_code="validation.input_failed",
                error=str(exc),
                context=context,
            )
            self._emit_session_finished(context, result)
            return result

        decision = self.permission_pipeline.check(command, context)
        if not decision.allowed:
            result = self.result_factory.failure(
                name=command.name,
                error_code=decision.error_code or "permission.denied",
                error=decision.reason,
                context=context,
            )
            self._emit_session_finished(context, result)
            return result

        result = self.tool_executor.execute(
            command=command,
            handler=self._handler_for(command),
            context=context,
        )
        self._emit_session_finished(context, result)
        return result

    def _handler_for(self, command: Command):
        def handler(context: ExecutionContext) -> CommandResult:
            return command.execute(
                event_stream=None,
                execution_context=context,
                event_bus=self.event_bus,
                **context.user_input,
            )

        return handler

    def _emit_session_finished(self, context: ExecutionContext, result: ToolResult) -> None:
        self._emit(
            "session.finished",
            context,
            {
                "command": context.command_name,
                "ok": result.ok,
                "error_code": result.metadata.get("error_code"),
            },
        )

    def _emit(
        self,
        event_type: str,
        context: ExecutionContext,
        payload: dict[str, object],
        *,
        source: str = "session_runtime",
    ) -> None:
        self.event_bus.emit(
            event_type,
            turn_id=context.turn_id,
            source=source,
            payload=payload,
        )


def _schema_input(value: Any) -> Any:
    """Normalize Python-native path values before JSON Schema validation."""
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {key: _schema_input(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_schema_input(child) for child in value]
    return value
