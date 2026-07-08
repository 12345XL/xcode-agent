from __future__ import annotations

from typing import Any

from xcode_agent.commands.base import CommandResult
from xcode_agent.external_tools.manifest import ExternalToolManifest


class MCPToolAdapter:
    def __init__(
        self,
        manifest: ExternalToolManifest,
        *,
        manager: Any | None = None,
        server_name: str | None = None,
        tool_name: str | None = None,
        configured: bool = False,
    ) -> None:
        self.manifest = manifest
        self.manager = manager
        self.server_name = server_name
        self.tool_name = tool_name
        self.configured = configured

    def invoke(self, payload: dict[str, Any]) -> CommandResult:
        if (
            not self.configured
            or self.manager is None
            or not self.server_name
            or not self.tool_name
        ):
            return CommandResult(
                ok=False,
                content={"error": "MCP tool is not configured."},
                metadata={"error_code": "external_tool.mcp_not_configured"},
            )
        return self.manager.call_tool(self.server_name, self.tool_name, payload)
