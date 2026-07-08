import json
import sys

from xcode_agent.cli import main, print_json


class EncodingLimitedStdout:
    def __init__(self) -> None:
        self.output = ""

    def write(self, text: str) -> int:
        text.encode("gbk")
        self.output += text
        return len(text)

    def flush(self) -> None:
        return None


def test_cli_version_smoke(capsys):
    main(["--version"])

    output = capsys.readouterr().out.strip()

    assert output == "xcode-agent 0.1.0"


def test_cli_doctor_uses_command_registry(capsys):
    main(["doctor"])

    output = json.loads(capsys.readouterr().out)

    assert output["status"] == "ok"
    assert "pytest" in output["dev_tools"]
    assert "ruff" in output["dev_tools"]
    expected_capabilities = {
        "execution_context": True,
        "event_bus": True,
        "permission_pipeline": True,
        "workspace_scope_resolver": True,
        "tool_executor": True,
        "output_validator": True,
        "dev_tools_check": True,
    }
    for capability, enabled in expected_capabilities.items():
        assert output["phase_b_capabilities"][capability] is enabled


def test_cli_init_and_workspace_info_smoke(tmp_path, capsys):
    main(["init", str(tmp_path)])
    init_output = json.loads(capsys.readouterr().out)

    main(["workspace", "info", str(tmp_path)])
    info_output = json.loads(capsys.readouterr().out)

    assert init_output["ok"] is True
    assert info_output["ok"] is True
    assert info_output["content"]["root"] == str(tmp_path.resolve())


def test_cli_tool_list_smoke(capsys):
    main(["tool", "list"])

    output = json.loads(capsys.readouterr().out)

    assert {tool["name"] for tool in output} >= {"FileRead", "FileSearch", "ContentSearch"}


def test_print_json_falls_back_to_ascii_when_stdout_encoding_rejects_unicode(monkeypatch):
    stream = EncodingLimitedStdout()
    monkeypatch.setattr(sys, "stdout", stream)

    print_json({"diff": "\ufeffvalue"})

    assert "\\ufeffvalue" in stream.output
