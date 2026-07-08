from xcode_agent.agent.observations import summarize_tool_result
from xcode_agent.core.runtime_types import ToolResult


def test_pytest_result_keeps_failed_tests_assertions_and_tail():
    stdout = "\n".join(
        [
            "============================= test session starts =============================",
            "tests/test_app.py::test_ok PASSED",
            "____________________________ test_addition ____________________________",
            "tests/test_app.py:12: AssertionError",
            "E       assert 1 == 2",
            "=========================== short test summary info ===========================",
            "FAILED tests/test_app.py::test_addition - AssertionError",
            "1 failed, 1 passed in 0.10s",
        ]
    )
    result = ToolResult(
        name="run.pytest",
        ok=False,
        content={
            "command": ["python", "-m", "pytest", "-q"],
            "exit_code": 1,
            "stdout": stdout + "\n" + ("noise\n" * 500),
            "stderr": "pytest warning tail",
            "error": "run.pytest exited with code 1",
        },
        metadata={"exit_code": 1, "error_code": "run.pytest.failed"},
    )

    summary = summarize_tool_result(result, max_chars=6_000)

    assert "run.pytest returned error" in summary
    assert "command: python -m pytest -q" in summary
    assert "FAILED tests/test_app.py::test_addition" in summary
    assert "AssertionError" in summary
    assert "pytest output tail" in summary
    assert "pytest warning tail" in summary


def test_search_result_keeps_paths_line_numbers_and_counts():
    result = ToolResult(
        name="ContentSearch",
        ok=True,
        content=[
            {"path": "src/app.py", "line": 10, "text": "def target(): pass"},
            {"path": "tests/test_app.py", "line": 5, "text": "target()"},
        ],
        metadata={"searched_files": 12, "matched_files": 2, "truncated": False},
    )

    summary = summarize_tool_result(result)

    assert "matches: 2" in summary
    assert "src/app.py:10: def target(): pass" in summary
    assert "tests/test_app.py:5: target()" in summary


def test_diff_result_keeps_file_headers_and_hunks():
    diff = "\n".join(
        [
            "diff --git a/src/app.py b/src/app.py",
            "--- a/src/app.py",
            "+++ b/src/app.py",
            "@@ -1,3 +1,4 @@",
            " def app():",
            "-    return 'old'",
            "+    return 'new'",
        ]
    )
    result = ToolResult(
        name="git.diff",
        ok=True,
        content={
            "command": ["git", "diff"],
            "exit_code": 0,
            "stdout": diff,
            "stderr": "",
        },
        metadata={"exit_code": 0},
    )

    summary = summarize_tool_result(result)

    assert "diff summary" in summary
    assert "diff --git a/src/app.py b/src/app.py" in summary
    assert "@@ -1,3 +1,4 @@" in summary
    assert "+    return 'new'" in summary


def test_generic_command_result_keeps_stderr_tail():
    result = ToolResult(
        name="run.custom",
        ok=False,
        content={
            "command": ["tool", "--flag"],
            "exit_code": 2,
            "stdout": "stdout noise\n" * 200,
            "stderr": "important stderr line\n",
            "error": "tool failed",
        },
        metadata={"exit_code": 2, "error_code": "run.custom.failed"},
    )

    summary = summarize_tool_result(result, max_chars=4_000)

    assert "stderr tail" in summary
    assert "important stderr line" in summary
    assert "error_code: run.custom.failed" in summary


def test_final_limit_preserves_important_stderr_tail():
    result = ToolResult(
        name="run.custom",
        ok=False,
        content={
            "command": ["tool"],
            "exit_code": 1,
            "stdout": "A" * 100_000,
            "stderr": "IMPORTANT_ERROR_AT_END",
            "error": "tool failed",
        },
        metadata={"error_code": "run.custom.failed"},
    )

    summary = summarize_tool_result(result, max_chars=5_000)

    assert len(summary) <= 5_000
    assert "IMPORTANT_ERROR_AT_END" in summary
