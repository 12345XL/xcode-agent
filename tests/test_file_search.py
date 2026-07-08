from xcode_agent.tools import default_tool_registry
from xcode_agent.tools.base import ToolContext
from xcode_agent.tools.runtime import ToolRuntime
from xcode_agent.workspace.workspace import Workspace


def runtime_for(tmp_path):
    ws = Workspace.init(tmp_path)
    return ToolRuntime(default_tool_registry(), context=ToolContext(workspace=ws))


def test_file_search_filters_denied_paths(tmp_path):
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=x", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("x", encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run("FileSearch", {"pattern": "**/*"})

    assert result.ok is True
    assert "a.txt" in result.content
    assert ".env" not in result.content
    assert ".git/config" not in result.content
    assert result.metadata["skipped"] >= 1


def test_file_search_reports_truncation(tmp_path):
    for idx in range(3):
        (tmp_path / f"{idx}.txt").write_text(str(idx), encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run("FileSearch", {"pattern": "*.txt", "limit": 2})

    assert result.ok is True
    assert len(result.content) == 2
    assert result.metadata["truncated"] is True
