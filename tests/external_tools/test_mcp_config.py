import pytest

from xcode_agent.config import ProductConfigLoader
from xcode_agent.external_tools.mcp_config import (
    MCPConfig,
    update_workspace_mcp_server_enabled,
)
from xcode_agent.platform.errors import PlatformError


def test_mcp_config_defaults_to_disabled_and_empty():
    config = MCPConfig.default()

    assert config.enabled is False
    assert config.enabled_servers() == {}
    assert config.to_dict()["servers"] == {}


def test_mcp_config_parses_stdio_server_and_redacts_secret_env():
    config = MCPConfig.from_mapping(
        {
            "enabled": True,
            "servers": {
                "filesystem": {
                    "enabled": True,
                    "transport": "stdio",
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-filesystem", "."],
                    "env": {"API_TOKEN": "secret-token", "PLAIN": "visible"},
                    "cwd": ".",
                }
            },
        }
    )

    server = config.servers["filesystem"]
    assert server.command == "npx"
    assert server.args[-1] == "."
    redacted = config.to_dict(redact=True)
    assert redacted["servers"]["filesystem"]["env"]["API_TOKEN"] == "[REDACTED]"
    assert redacted["servers"]["filesystem"]["env"]["PLAIN"] == "visible"


@pytest.mark.parametrize(
    ("data", "error_code"),
    [
        (
            {"servers": {"bad/name": {"transport": "stdio", "command": "npx"}}},
            "external_tool.mcp_config_invalid",
        ),
        (
            {"servers": {"filesystem": {"transport": "stdio"}}},
            "external_tool.mcp_config_invalid",
        ),
        (
            {"servers": {"filesystem": {"transport": "sse", "command": "npx"}}},
            "external_tool.mcp_transport_unsupported",
        ),
        ({"servers": {"filesystem": "npx"}}, "external_tool.mcp_config_invalid"),
    ],
)
def test_mcp_config_rejects_invalid_server_entries(data, error_code):
    with pytest.raises(PlatformError) as exc:
        MCPConfig.from_mapping(data)

    assert exc.value.error_code == error_code


def test_product_config_show_and_validate_redact_mcp_env(tmp_path, monkeypatch):
    user_config = tmp_path / "user"
    monkeypatch.setenv("XCODE_AGENT_CONFIG_HOME", str(user_config))
    config_dir = tmp_path / ".xcode-agent"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        """
[mcp]
enabled = true

[mcp.servers.filesystem]
enabled = true
transport = "stdio"
command = "npx"

[mcp.servers.filesystem.env]
SECRET_TOKEN = "do-not-print"
PLAIN = "ok"
""",
        encoding="utf-8",
    )

    loader = ProductConfigLoader(tmp_path)

    for content in [loader.show(), loader.validate()]:
        env = content["platform"]["mcp"]["servers"]["filesystem"]["env"]
        assert env["SECRET_TOKEN"] == "[REDACTED]"
        assert env["PLAIN"] == "ok"


def test_update_workspace_mcp_server_enabled_preserves_other_config(tmp_path):
    config_path = tmp_path / ".xcode-agent" / "config.toml"
    config_path.parent.mkdir()
    config_path.write_text(
        """
mode = "local"

[mcp.servers.filesystem]
transport = "stdio"
command = "npx"

[metadata]
owner = "dev"
""",
        encoding="utf-8",
    )

    update_workspace_mcp_server_enabled(config_path, "filesystem", enabled=False)

    text = config_path.read_text(encoding="utf-8")
    assert "[mcp.servers.filesystem]\nenabled = false" in text
    assert 'owner = "dev"' in text
