from __future__ import annotations

from typing import Any

__all__ = [
    "EchoExternalToolAdapter",
    "ExternalToolAdapter",
    "ExternalToolCommand",
    "ExternalToolManifest",
    "ExternalToolPolicy",
    "MCPToolAdapter",
]


def __getattr__(name: str) -> Any:
    if name in {"EchoExternalToolAdapter", "ExternalToolAdapter", "ExternalToolCommand"}:
        from xcode_agent.external_tools.adapter import (
            EchoExternalToolAdapter,
            ExternalToolAdapter,
            ExternalToolCommand,
        )

        return {
            "EchoExternalToolAdapter": EchoExternalToolAdapter,
            "ExternalToolAdapter": ExternalToolAdapter,
            "ExternalToolCommand": ExternalToolCommand,
        }[name]
    if name == "ExternalToolManifest":
        from xcode_agent.external_tools.manifest import ExternalToolManifest

        return ExternalToolManifest
    if name == "ExternalToolPolicy":
        from xcode_agent.external_tools.policy import ExternalToolPolicy

        return ExternalToolPolicy
    if name == "MCPToolAdapter":
        from xcode_agent.external_tools.mcp_adapter import MCPToolAdapter

        return MCPToolAdapter
    raise AttributeError(name)
