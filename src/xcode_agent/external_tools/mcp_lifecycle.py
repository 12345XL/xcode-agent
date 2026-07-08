from __future__ import annotations

import asyncio
import re
import threading
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from xcode_agent.commands.base import CommandResult
from xcode_agent.external_tools.adapter import ExternalToolCommand
from xcode_agent.external_tools.manifest import ExternalToolManifest
from xcode_agent.external_tools.mcp_adapter import MCPToolAdapter
from xcode_agent.external_tools.mcp_config import MCPServerConfig
from xcode_agent.external_tools.policy import ExternalToolPolicy
from xcode_agent.platform.config import PlatformConfig, resolve_policy_profile


@dataclass(frozen=True)
class MCPToolDefinition:
    server_name: str
    original_name: str
    command_name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "server": self.server_name,
            "original_name": self.original_name,
            "command_name": self.command_name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


@dataclass
class MCPServerStatus:
    name: str
    configured: bool = True
    enabled: bool = False
    connected: bool = False
    tool_count: int = 0
    last_error: str | None = None
    last_checked_at: str | None = None
    stderr_log_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "configured": self.configured,
            "enabled": self.enabled,
            "connected": self.connected,
            "tool_count": self.tool_count,
            "last_error": self.last_error,
            "last_checked_at": self.last_checked_at,
            "stderr_log_path": self.stderr_log_path,
        }


class MCPClientLike(Protocol):
    def connect(self) -> None: ...

    def list_tools(self) -> list[dict[str, Any]]: ...

    def call_tool(self, name: str, payload: dict[str, Any]) -> Any: ...

    def close(self) -> None: ...


class MCPClientFactory:
    def create(
        self,
        server: MCPServerConfig,
        *,
        root: Path,
        stderr_log_path: Path,
    ) -> MCPClientLike:
        return SDKMCPClient(server, root=root, stderr_log_path=stderr_log_path)


class SDKMCPClient:
    def __init__(self, server: MCPServerConfig, *, root: Path, stderr_log_path: Path) -> None:
        self.server = server
        self.root = root
        self.stderr_log_path = stderr_log_path
        self.loop: asyncio.AbstractEventLoop | None = None
        self.thread: threading.Thread | None = None
        self.exit_stack: AsyncExitStack | None = None
        self.session: Any = None

    def connect(self) -> None:
        self._ensure_loop()
        assert self.loop is not None
        future = asyncio.run_coroutine_threadsafe(self._connect(), self.loop)
        future.result(timeout=60)

    def list_tools(self) -> list[dict[str, Any]]:
        self.connect()
        assert self.loop is not None
        future = asyncio.run_coroutine_threadsafe(self._list_tools(), self.loop)
        return future.result(timeout=60)

    def call_tool(self, name: str, payload: dict[str, Any]) -> Any:
        self.connect()
        assert self.loop is not None
        future = asyncio.run_coroutine_threadsafe(self._call_tool(name, payload), self.loop)
        return future.result(timeout=120)

    def close(self) -> None:
        if self.loop is None:
            return
        future = asyncio.run_coroutine_threadsafe(self._close(), self.loop)
        future.result(timeout=30)
        self.loop.call_soon_threadsafe(self.loop.stop)
        if self.thread is not None:
            self.thread.join(timeout=5)
        self.loop = None
        self.thread = None

    def _ensure_loop(self) -> None:
        if self.loop is not None and self.thread is not None and self.thread.is_alive():
            return
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def _run_loop(self) -> None:
        assert self.loop is not None
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    async def _connect(self) -> None:
        if self.session is not None:
            return
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as exc:
            raise RuntimeError(
                "Install MCP support with `pip install -e .[mcp]`."
            ) from exc
        cwd = self.server.cwd or str(self.root)
        params = StdioServerParameters(
            command=str(self.server.command),
            args=list(self.server.args),
            env=dict(self.server.env) or None,
            cwd=str((self.root / cwd).resolve()) if not Path(cwd).is_absolute() else cwd,
        )
        self.exit_stack = AsyncExitStack()
        read, write = await self.exit_stack.enter_async_context(stdio_client(params))
        self.session = await self.exit_stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()

    async def _list_tools(self) -> list[dict[str, Any]]:
        result = await self.session.list_tools()
        tools = getattr(result, "tools", result)
        return [_tool_to_dict(tool) for tool in tools]

    async def _call_tool(self, name: str, payload: dict[str, Any]) -> Any:
        return await self.session.call_tool(name, payload)

    async def _close(self) -> None:
        if self.exit_stack is not None:
            await self.exit_stack.aclose()
        self.exit_stack = None
        self.session = None


class MCPManager:
    def __init__(
        self,
        root: str | Path,
        config: PlatformConfig,
        *,
        client_factory: MCPClientFactory | None = None,
        persistent: bool = False,
    ) -> None:
        self.root = Path(root).resolve()
        self.platform_config = config
        self.config = config.mcp
        self.client_factory = client_factory or MCPClientFactory()
        self.persistent = persistent
        self.clients: dict[str, MCPClientLike] = {}
        self.tools: dict[str, list[MCPToolDefinition]] = {}
        self.statuses: dict[str, MCPServerStatus] = {}

    def list_servers(self) -> list[dict[str, Any]]:
        return [
            {
                "name": server.name,
                "enabled": server.enabled,
                "transport": server.transport,
                "command": server.command,
                "tool_count": len(self.tools.get(server.name, [])),
            }
            for server in self.config.servers.values()
        ]

    def status(self) -> dict[str, Any]:
        for name, server in self.config.servers.items():
            self.statuses.setdefault(
                name,
                MCPServerStatus(
                    name=name,
                    enabled=server.enabled,
                    stderr_log_path=str(self._stderr_log_path(name)),
                ),
            )
        return {
            "enabled": self.config.enabled,
            "autostart": self.config.autostart,
            "servers": [status.to_dict() for status in self.statuses.values()],
            "tool_count": sum(len(tools) for tools in self.tools.values()),
        }

    def start(self) -> None:
        if not self.config.enabled:
            return
        for name in self.config.enabled_servers():
            self.connect_server(name)

    def stop(self) -> None:
        for name in list(self.clients):
            self.disconnect_server(name)

    def connect_server(self, name: str) -> MCPServerStatus:
        server = self.config.servers[name]
        status = MCPServerStatus(
            name=name,
            enabled=server.enabled,
            stderr_log_path=str(self._stderr_log_path(name)),
        )
        self.statuses[name] = status
        if not self.config.enabled or not server.enabled:
            status.last_checked_at = _now()
            return status
        client = self.clients.get(name)
        if client is None:
            client = self.client_factory.create(
                server,
                root=self.root,
                stderr_log_path=self._stderr_log_path(name),
            )
        try:
            client.connect()
            raw_tools = client.list_tools()
            definitions = [
                self._tool_definition(server.name, raw_tool) for raw_tool in raw_tools
            ]
            self.tools[name] = definitions
            status.connected = True
            status.tool_count = len(definitions)
            status.last_checked_at = _now()
            if self.persistent:
                self.clients[name] = client
            else:
                client.close()
        except Exception as exc:
            status.connected = False
            status.last_error = _error_code_for_exception(exc)
            status.last_checked_at = _now()
            self.tools.pop(name, None)
            try:
                client.close()
            except Exception:
                pass
        return status

    def disconnect_server(self, name: str) -> None:
        client = self.clients.pop(name, None)
        if client is not None:
            client.close()
        self.tools.pop(name, None)
        status = self.statuses.get(name)
        if status is not None:
            status.connected = False
            status.tool_count = 0
            status.last_checked_at = _now()

    def check(self, server_name: str | None = None) -> dict[str, Any]:
        targets = [server_name] if server_name else list(self.config.servers)
        results = []
        for name in targets:
            if name not in self.config.servers:
                results.append(
                    {
                        "name": name,
                        "ok": False,
                        "error_code": "external_tool.mcp_server_not_found",
                    }
                )
                continue
            status = self.connect_server(name)
            results.append(
                {
                    "name": name,
                    "ok": status.connected,
                    "status": status.to_dict(),
                    "tools": [tool.to_dict() for tool in self.tools.get(name, [])],
                }
            )
        return {"ok": all(item["ok"] for item in results), "servers": results}

    def tool_definitions(self, server_name: str | None = None) -> list[MCPToolDefinition]:
        if not self.tools and self.config.enabled:
            self.start()
        if server_name:
            return list(self.tools.get(server_name, []))
        return [tool for tools in self.tools.values() for tool in tools]

    def build_commands(self) -> list[ExternalToolCommand]:
        policy_profile = resolve_policy_profile(self.platform_config)
        policy = ExternalToolPolicy(
            allow_external_tools=policy_profile.allow_external_tools,
            allowed_tools=list(self.config.allowed_tools),
            require_approval=True,
            allow_network=policy_profile.allow_network,
        )
        commands = []
        for tool in self.tool_definitions():
            manifest = ExternalToolManifest.create(
                name=tool.original_name,
                command_name=tool.command_name,
                description=tool.description,
                input_schema=tool.input_schema,
                metadata={"server": tool.server_name, "original_name": tool.original_name},
            )
            adapter = MCPToolAdapter(
                manifest,
                manager=self,
                server_name=tool.server_name,
                tool_name=tool.original_name,
                configured=True,
            )
            commands.append(ExternalToolCommand(adapter, policy=policy))
        return commands

    def call_tool(self, server_name: str, tool_name: str, payload: dict[str, Any]) -> CommandResult:
        server = self.config.servers.get(server_name)
        if server is None:
            return CommandResult(
                ok=False,
                content={"error": f"MCP server not found: {server_name}"},
                metadata={"error_code": "external_tool.mcp_server_not_found"},
            )
        client = self.clients.get(server_name)
        close_after = False
        if client is None:
            client = self.client_factory.create(
                server,
                root=self.root,
                stderr_log_path=self._stderr_log_path(server_name),
            )
            close_after = not self.persistent
        try:
            result = client.call_tool(tool_name, payload)
            if self.persistent:
                self.clients[server_name] = client
            return CommandResult(
                ok=True,
                content=_normalize_tool_result(result),
                metadata={"server": server_name, "tool": tool_name},
            )
        except Exception as exc:
            return CommandResult(
                ok=False,
                content={"error": str(exc)},
                metadata={"error_code": _error_code_for_exception(exc)},
            )
        finally:
            if close_after:
                try:
                    client.close()
                except Exception:
                    pass

    def _tool_definition(self, server_name: str, raw_tool: dict[str, Any]) -> MCPToolDefinition:
        original_name = str(raw_tool.get("name", "tool"))
        command_name = (
            f"{self.config.tool_prefix}.{_sanitize_name(server_name)}."
            f"{_sanitize_name(original_name)}"
        )[:96]
        return MCPToolDefinition(
            server_name=server_name,
            original_name=original_name,
            command_name=command_name,
            description=str(raw_tool.get("description") or f"MCP tool {original_name}"),
            input_schema=dict(raw_tool.get("inputSchema") or raw_tool.get("input_schema") or {}),
        )

    def _stderr_log_path(self, server_name: str) -> Path:
        path = self.root / ".xcode" / "logs" / "mcp" / f"{_sanitize_name(server_name)}.stderr.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


def _tool_to_dict(tool: Any) -> dict[str, Any]:
    if isinstance(tool, dict):
        return dict(tool)
    if hasattr(tool, "model_dump"):
        return dict(tool.model_dump(by_alias=True, exclude_none=True))
    data = {
        "name": getattr(tool, "name", "tool"),
        "description": getattr(tool, "description", ""),
        "inputSchema": getattr(tool, "inputSchema", getattr(tool, "input_schema", {})),
    }
    return data


def _normalize_tool_result(result: Any) -> Any:
    if hasattr(result, "model_dump"):
        return result.model_dump(exclude_none=True)
    if hasattr(result, "content"):
        content = result.content
        if isinstance(content, list):
            texts = [getattr(item, "text", None) for item in content]
            text_items = [item for item in texts if item]
            if text_items:
                return {"text": "\n".join(text_items)}
        return {"content": str(content)}
    return result


def _sanitize_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_") or "tool"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _error_code_for_exception(exc: Exception) -> str:
    if isinstance(exc, RuntimeError) and "pip install -e .[mcp]" in str(exc):
        return "external_tool.mcp_dependency_missing"
    return "external_tool.mcp_error"
