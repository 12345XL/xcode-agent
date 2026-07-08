from xcode_agent.tools import default_tool_registry
from xcode_agent.tools.base import ToolContext
from xcode_agent.tools.runtime import ToolRuntime
from xcode_agent.workspace.workspace import Workspace


def runtime_for(tmp_path):
    ws = Workspace.init(tmp_path)
    return ToolRuntime(default_tool_registry(), context=ToolContext(workspace=ws))


def test_file_read_rejects_binary_file(tmp_path):
    (tmp_path / "image.bin").write_bytes(b"abc\x00def")
    runtime = runtime_for(tmp_path)

    result = runtime.run("FileRead", {"path": "image.bin"})

    assert result.ok is False
    assert result.metadata["is_binary"] is True
    assert result.content["reason"] == "binary_file"


def test_file_read_reports_decode_error(tmp_path):
    (tmp_path / "latin1.txt").write_bytes(b"\xff")
    runtime = runtime_for(tmp_path)

    result = runtime.run("FileRead", {"path": "latin1.txt", "encoding": "utf-8"})

    assert result.ok is False
    assert result.content["reason"] == "decode_error"
    assert result.metadata["is_binary"] is False
