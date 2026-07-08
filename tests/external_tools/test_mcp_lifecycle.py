from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.external_tools.mcp_lifecycle import MCPClientFactory, MCPManager
from xcode_agent.platform.config import PlatformConfig


class FakeMCPClient:
    def __init__(self) -> None:
        self.connected = False
        self.closed = False
        self.calls: list[tuple[str, dict]] = []

    def connect(self) -> None:
        self.connected = True

    def list_tools(self) -> list[dict]:
        return [
            {
                "name": "echo.tool",
                "description": "Echo payload",
                "inputSchema": {
                    "type": "object",
                    "properties": {"value": {"type": "string"}},
                    "additionalProperties": False,
                },
            }
        ]

    def call_tool(self, name: str, payload: dict) -> dict:
        self.calls.append((name, payload))
        return {"name": name, "payload": payload}

    def close(self) -> None:
        self.closed = True


class FakeMCPClientFactory(MCPClientFactory):
    def __init__(self) -> None:
        self.clients: list[FakeMCPClient] = []

    def create(self, server, *, root, stderr_log_path):
        client = FakeMCPClient()
        self.clients.append(client)
        return client


def platform_config(*, allow_tool: bool = False) -> PlatformConfig:
    allowed_tools = ["external.mcp.filesystem.echo_tool"] if allow_tool else []
    return PlatformConfig.from_mapping(
        {
            "policy_profile": "offline_external_review" if allow_tool else "default",
            "mcp": {
                "enabled": True,
                "allowed_tools": allowed_tools,
                "servers": {
                    "filesystem": {
                        "enabled": True,
                        "transport": "stdio",
                        "command": "fake-mcp",
                    }
                },
            },
        }
    )


def test_cli_style_manager_connects_lists_and_closes_each_check(tmp_path):
    factory = FakeMCPClientFactory()
    manager = MCPManager(
        tmp_path,
        platform_config(),
        client_factory=factory,
        persistent=False,
    )

    result = manager.check()

    assert result["ok"] is True
    assert result["servers"][0]["tools"][0]["command_name"] == "external.mcp.filesystem.echo_tool"
    assert factory.clients[0].closed is True
    assert manager.status()["tool_count"] == 1


def test_tui_style_manager_keeps_connection_then_closes_on_disconnect(tmp_path):
    factory = FakeMCPClientFactory()
    manager = MCPManager(
        tmp_path,
        platform_config(),
        client_factory=factory,
        persistent=True,
    )

    manager.start()

    assert manager.status()["servers"][0]["connected"] is True
    assert factory.clients[0].closed is False

    manager.disconnect_server("filesystem")

    assert factory.clients[0].closed is True
    assert manager.status()["servers"][0]["connected"] is False


def test_mcp_command_requires_approval_by_default_through_session_runtime(tmp_path):
    manager = MCPManager(
        tmp_path,
        platform_config(),
        client_factory=FakeMCPClientFactory(),
        persistent=False,
    )
    registry = CommandRegistry()
    for command in manager.build_commands():
        registry.register(command)

    result = SessionRuntime(registry).run(
        "external.mcp.filesystem.echo_tool",
        {"value": "hello"},
        workspace=tmp_path,
    )

    assert result.ok is False
    assert result.metadata["error_code"] == "external_tool.approval_required"


def test_mcp_command_runs_when_external_policy_allows_exact_tool(tmp_path):
    factory = FakeMCPClientFactory()
    manager = MCPManager(
        tmp_path,
        platform_config(allow_tool=True),
        client_factory=factory,
        persistent=False,
    )
    registry = CommandRegistry()
    for command in manager.build_commands():
        registry.register(command)

    result = SessionRuntime(registry).run(
        "external.mcp.filesystem.echo_tool",
        {"value": "hello"},
        workspace=tmp_path,
    )

    assert result.ok is True
    assert result.content["payload"] == {"value": "hello"}
    assert factory.clients[-1].calls == [("echo.tool", {"value": "hello"})]


def test_one_mcp_server_failure_does_not_hide_other_servers(tmp_path):
    class FailingClient(FakeMCPClient):
        def connect(self) -> None:
            raise RuntimeError("boom")

    class MixedFactory(MCPClientFactory):
        def create(self, server, *, root, stderr_log_path):
            return FailingClient() if server.name == "bad" else FakeMCPClient()

    config = PlatformConfig.from_mapping(
        {
            "mcp": {
                "enabled": True,
                "servers": {
                    "bad": {"enabled": True, "transport": "stdio", "command": "bad"},
                    "good": {"enabled": True, "transport": "stdio", "command": "good"},
                },
            }
        }
    )
    manager = MCPManager(tmp_path, config, client_factory=MixedFactory(), persistent=False)

    result = manager.check()

    assert result["ok"] is False
    statuses = {item["name"]: item for item in result["servers"]}
    assert statuses["bad"]["ok"] is False
    assert statuses["good"]["ok"] is True
