from xcode_agent.tools import default_tool_registry
from xcode_agent.tools.base import ToolContext
from xcode_agent.tools.runtime import ToolRuntime
from xcode_agent.workspace.workspace import Workspace


def runtime_for(tmp_path):
    ws = Workspace.init(tmp_path)
    return ToolRuntime(default_tool_registry(), context=ToolContext(workspace=ws))


def test_content_search_finds_text_matches(tmp_path):
    (tmp_path / "a.txt").write_text("alpha\nneedle\n", encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run("ContentSearch", {"query": "needle", "pattern": "*.txt"})

    assert result.ok is True
    assert result.content == [{"path": "a.txt", "line": 2, "text": "needle"}]
    assert result.metadata["searched_files"] == 1
    assert result.metadata["matched_files"] == 1


def test_content_search_skips_binary_large_and_denied_files(tmp_path):
    (tmp_path / "good.txt").write_text("needle", encoding="utf-8")
    (tmp_path / "binary.bin").write_bytes(b"abc\x00needle")
    (tmp_path / "large.txt").write_text("needle" * 10, encoding="utf-8")
    (tmp_path / ".env").write_text("needle", encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run(
        "ContentSearch",
        {"query": "needle", "pattern": "**/*", "max_bytes_per_file": 10},
    )

    assert result.ok is True
    assert result.metadata["skipped_reasons"]["binary"] == 1
    assert result.metadata["skipped_reasons"]["too_large"] >= 1
    assert result.metadata["skipped_reasons"]["path_denied"] >= 1


def test_content_search_reports_result_truncation(tmp_path):
    (tmp_path / "a.txt").write_text("needle\nneedle\nneedle\n", encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run("ContentSearch", {"query": "needle", "pattern": "*.txt", "limit": 2})

    assert result.ok is True
    assert len(result.content) == 2
    assert result.metadata["truncated"] is True


def test_content_search_reports_max_files_truncation(tmp_path):
    (tmp_path / "a.txt").write_text("needle", encoding="utf-8")
    (tmp_path / "b.txt").write_text("needle", encoding="utf-8")
    runtime = runtime_for(tmp_path)

    result = runtime.run(
        "ContentSearch",
        {"query": "needle", "pattern": "*.txt", "max_files": 1},
    )

    assert result.ok is True
    assert result.metadata["searched_files"] == 1
    assert result.metadata["truncated"] is True
