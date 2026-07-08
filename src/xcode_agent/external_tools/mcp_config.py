from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from xcode_agent.platform.errors import PlatformError

_SERVER_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_SECRET_KEY_PARTS = ("api_key", "authorization", "password", "secret", "token")


@dataclass(frozen=True)
class MCPServerConfig:
    name: str
    enabled: bool = True
    transport: str = "stdio"
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, name: str, data: dict[str, Any]) -> MCPServerConfig:
        if not _SERVER_NAME_RE.fullmatch(name):
            raise PlatformError(
                f"Invalid MCP server name: {name}",
                error_code="external_tool.mcp_config_invalid",
            )
        transport = str(data.get("transport", "stdio"))
        if transport != "stdio":
            raise PlatformError(
                f"Unsupported MCP transport: {transport}",
                error_code="external_tool.mcp_transport_unsupported",
            )
        command = data.get("command")
        if not isinstance(command, str) or not command.strip():
            raise PlatformError(
                f"MCP stdio server {name} requires command.",
                error_code="external_tool.mcp_config_invalid",
            )
        args = data.get("args", [])
        if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
            raise PlatformError(
                f"MCP server {name} args must be list[str].",
                error_code="external_tool.mcp_config_invalid",
            )
        env = data.get("env", {})
        if not isinstance(env, dict):
            raise PlatformError(
                f"MCP server {name} env must be a table.",
                error_code="external_tool.mcp_config_invalid",
            )
        metadata = data.get("metadata", {})
        return cls(
            name=name,
            enabled=bool(data.get("enabled", not bool(data.get("disabled", False)))),
            transport=transport,
            command=command.strip(),
            args=list(args),
            env={str(key): str(value) for key, value in env.items()},
            cwd=str(data["cwd"]) if data.get("cwd") is not None else None,
            metadata=dict(metadata) if isinstance(metadata, dict) else {},
        )

    def to_dict(self, *, redact: bool = False) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "transport": self.transport,
            "command": self.command,
            "args": list(self.args),
            "env": _redact_mapping(self.env) if redact else dict(self.env),
            "cwd": self.cwd,
            "metadata": _redact_mapping(self.metadata) if redact else dict(self.metadata),
        }


@dataclass(frozen=True)
class MCPConfig:
    enabled: bool = False
    autostart: bool = False
    tool_prefix: str = "external.mcp"
    connect_timeout_seconds: int = 30
    call_timeout_seconds: int = 120
    allowed_tools: list[str] = field(default_factory=list)
    servers: dict[str, MCPServerConfig] = field(default_factory=dict)

    @classmethod
    def default(cls) -> MCPConfig:
        return cls()

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None = None) -> MCPConfig:
        source = data or {}
        raw_servers = source.get("servers", {})
        if not isinstance(raw_servers, dict):
            raise PlatformError(
                "[mcp.servers] must be a table.",
                error_code="external_tool.mcp_config_invalid",
            )
        servers = {}
        for name, server_data in raw_servers.items():
            if not isinstance(server_data, dict):
                raise PlatformError(
                    f"MCP server {name} must be a table.",
                    error_code="external_tool.mcp_config_invalid",
                )
            servers[str(name)] = MCPServerConfig.from_mapping(str(name), dict(server_data))
        tool_prefix = str(source.get("tool_prefix", "external.mcp"))
        if not tool_prefix.startswith("external."):
            raise PlatformError(
                "MCP tool_prefix must start with external.",
                error_code="external_tool.mcp_config_invalid",
            )
        return cls(
            enabled=bool(source.get("enabled", False)),
            autostart=bool(source.get("autostart", False)),
            tool_prefix=tool_prefix,
            connect_timeout_seconds=max(1, int(source.get("connect_timeout_seconds", 30))),
            call_timeout_seconds=max(1, int(source.get("call_timeout_seconds", 120))),
            allowed_tools=[
                str(item)
                for item in source.get("allowed_tools", [])
                if isinstance(item, str)
            ],
            servers=servers,
        )

    def enabled_servers(self) -> dict[str, MCPServerConfig]:
        if not self.enabled:
            return {}
        return {name: server for name, server in self.servers.items() if server.enabled}

    def to_dict(self, *, redact: bool = False) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "autostart": self.autostart,
            "tool_prefix": self.tool_prefix,
            "connect_timeout_seconds": self.connect_timeout_seconds,
            "call_timeout_seconds": self.call_timeout_seconds,
            "allowed_tools": list(self.allowed_tools),
            "servers": {
                name: server.to_dict(redact=redact) for name, server in self.servers.items()
            },
        }


def update_workspace_mcp_server_enabled(
    config_path: str | Path,
    server_name: str,
    *,
    enabled: bool,
) -> None:
    path = Path(config_path)
    if not path.exists():
        raise PlatformError(
            f"Workspace config not found: {path}",
            error_code="external_tool.mcp_config_not_found",
        )
    text = path.read_text(encoding="utf-8")
    header = f"[mcp.servers.{server_name}]"
    lines = text.splitlines()
    try:
        start = next(index for index, line in enumerate(lines) if line.strip() == header)
    except StopIteration as exc:
        raise PlatformError(
            f"MCP server not found: {server_name}",
            error_code="external_tool.mcp_server_not_found",
        ) from exc
    end = len(lines)
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            end = index
            break
    replacement = f"enabled = {'true' if enabled else 'false'}"
    for index in range(start + 1, end):
        if lines[index].strip().startswith("enabled"):
            lines[index] = replacement
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return
    lines.insert(start + 1, replacement)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _redact_mapping(value: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, child in value.items():
        key_text = str(key)
        if _sensitive_key(key_text):
            result[key_text] = "[REDACTED]"
        elif isinstance(child, dict):
            result[key_text] = _redact_mapping(child)
        else:
            result[key_text] = child
    return result


def _sensitive_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(part in normalized for part in _SECRET_KEY_PARTS)
