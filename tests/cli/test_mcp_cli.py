import json

from xcode_agent.cli import main


def write_mcp_config(root):
    config_dir = root / ".xcode-agent"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        """
[mcp]
enabled = true

[mcp.servers.filesystem]
enabled = true
transport = "stdio"
command = "fake-mcp"
""",
        encoding="utf-8",
    )


def test_mcp_list_outputs_configured_servers(tmp_path, capsys):
    write_mcp_config(tmp_path)

    main(["mcp", "list", "--root", str(tmp_path)])

    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is True
    assert output["content"]["servers"][0]["name"] == "filesystem"
    assert output["content"]["servers"][0]["enabled"] is True


def test_mcp_status_outputs_lifecycle_shape(tmp_path, capsys):
    write_mcp_config(tmp_path)

    main(["mcp", "status", "--root", str(tmp_path)])

    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is True
    assert output["content"]["enabled"] is True
    assert output["content"]["servers"][0]["name"] == "filesystem"


def test_mcp_enable_disable_write_workspace_config(tmp_path, capsys):
    write_mcp_config(tmp_path)

    main(["mcp", "disable", "filesystem", "--root", str(tmp_path)])
    disabled = json.loads(capsys.readouterr().out)
    main(["mcp", "enable", "filesystem", "--root", str(tmp_path)])
    enabled = json.loads(capsys.readouterr().out)

    text = (tmp_path / ".xcode-agent" / "config.toml").read_text(encoding="utf-8")
    assert disabled["ok"] is True
    assert enabled["ok"] is True
    assert "enabled = true" in text


def test_mcp_check_reports_dependency_or_connect_error_without_crashing(tmp_path, capsys):
    write_mcp_config(tmp_path)

    main(["mcp", "check", "--root", str(tmp_path), "--server", "filesystem"])

    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is False
    assert output["content"]["ok"] is False
    error = output["content"]["servers"][0]["status"]["last_error"]
    assert error in {"external_tool.mcp_dependency_missing", "external_tool.mcp_error"}
