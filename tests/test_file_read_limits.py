from xcode_agent.tools import default_tool_registry
from xcode_agent.tools.base import ToolContext
from xcode_agent.tools.runtime import ToolRuntime
from xcode_agent.workspace.workspace import Workspace


def runtime_for(tmp_path):
    ws = Workspace.init(tmp_path)
    return ToolRuntime(default_tool_registry(), context=ToolContext(workspace=ws))


def test_file_read_reads_text_file_with_metadata(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run("FileRead", {"path": "README.md"})

    assert result.ok is True
    assert result.content == "hello"
    assert result.metadata["size_bytes"] == 5
    assert result.metadata["is_partial"] is False
    assert result.metadata["truncated"] is False


def test_file_read_large_file_defaults_to_partial_read(tmp_path):
    (tmp_path / "large.txt").write_text("abcdefghij", encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run("FileRead", {"path": "large.txt", "max_bytes": 4})

    assert result.ok is True
    assert result.content == "abcd"
    assert result.metadata["is_partial"] is True
    assert result.metadata["truncated"] is True


def test_file_read_supports_offset_and_limit(tmp_path):
    (tmp_path / "range.txt").write_text("0123456789", encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run("FileRead", {"path": "range.txt", "offset": 2, "limit": 3})

    assert result.ok is True
    assert result.content == "234"
    assert result.metadata["offset"] == 2
    assert result.metadata["limit"] == 3
    assert result.metadata["is_partial"] is True


def test_file_read_path_guard_rejection_is_permission_denied(tmp_path):
    runtime = runtime_for(tmp_path)

    result = runtime.run("FileRead", {"path": "../outside.txt"})

    assert result.ok is False
    assert result.metadata["reason"] == "permission_denied"
    assert result.metadata["error_code"] == "permission.denied"
