from __future__ import annotations

from xcode_agent.core.errors import ToolNotFoundError
from xcode_agent.core.event_stream import EventStream
from xcode_agent.tools.base import Tool


class ToolRegistry:
    def __init__(self, event_stream: EventStream | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        self.event_stream = event_stream

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool
        if self.event_stream is not None:
            self.event_stream.emit(
                "tool.registered",
                {
                    "tool": tool.name,
                    "risk_level": tool.metadata.risk_level.value,
                    "read_only": tool.metadata.is_read_only,
                },
            )

    def resolve(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ToolNotFoundError(f"Tool not found: {name}") from exc

    def list(self) -> list[Tool]:
        return list(self._tools.values())
