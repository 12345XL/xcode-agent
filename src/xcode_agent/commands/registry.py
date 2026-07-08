from __future__ import annotations

from typing import Any

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.core.errors import CommandNotFoundError
from xcode_agent.core.event_stream import EventStream


class CommandRegistry:
    def __init__(self) -> None:
        self._commands: dict[str, Command] = {}

    def register(self, command: Command) -> None:
        if command.name in self._commands:
            raise ValueError(f"Command already registered: {command.name}")
        self._commands[command.name] = command

    def resolve(self, name: str) -> Command:
        try:
            return self._commands[name]
        except KeyError as exc:
            raise CommandNotFoundError(f"Command not found: {name}") from exc

    def execute(
        self,
        name: str,
        event_stream: EventStream | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        """Legacy-compatible execution path.

        New command execution must go through SessionRuntime so permission,
        event, validation, and result semantics remain centralized. This method
        is retained for Phase A compatibility and tests.
        """
        command = self.resolve(name)
        if event_stream is not None:
            event_stream.emit(
                "command.started",
                {"command": command.name, "risk_level": command.risk_level.value},
            )
        try:
            result = command.execute(event_stream=event_stream, **kwargs)
        except Exception as exc:
            if event_stream is not None:
                event_stream.emit(
                    "command.failed",
                    {"command": command.name, "reason": "command_failed", "error": str(exc)},
                    level="error",
                )
            return CommandResult(
                ok=False,
                content={"error": str(exc), "reason": "command_failed"},
                metadata={"command": command.name},
            )
        if event_stream is not None:
            event_stream.emit(
                "command.finished",
                {"command": command.name, "ok": result.ok, "metadata": result.metadata},
            )
        return result

    def list(self) -> list[Command]:
        return list(self._commands.values())
