from __future__ import annotations

from typing import Any

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.tools import default_tool_registry


class ToolListCommand(Command):
    name = "tool.list"
    description = "List registered tools."
    input_schema = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }

    def execute(
        self,
        event_stream: EventStream | None = None,
        execution_context: ExecutionContext | None = None,
        **kwargs,
    ) -> CommandResult:
        agent_commands: list[dict[str, Any]] | None = None
        if execution_context is not None:
            value = execution_context.metadata.get("agent_commands")
            if isinstance(value, list):
                agent_commands = value
        if agent_commands is not None:
            return CommandResult(ok=True, content=agent_commands)
        registry = default_tool_registry(event_stream=event_stream)
        return CommandResult(
            ok=True,
            content=[
                {
                    "name": tool.name,
                    "description": tool.metadata.description,
                    "read_only": tool.metadata.is_read_only,
                    "risk_level": tool.metadata.risk_level.value,
                }
                for tool in registry.list()
            ],
        )
