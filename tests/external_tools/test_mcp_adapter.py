from xcode_agent.external_tools import ExternalToolManifest, MCPToolAdapter


def test_mcp_adapter_returns_not_configured_error():
    manifest = ExternalToolManifest.create(
        name="mcp",
        command_name="external.mcp",
        description="MCP tool",
    )

    result = MCPToolAdapter(manifest).invoke({})

    assert result.ok is False
    assert result.metadata["error_code"] == "external_tool.mcp_not_configured"

