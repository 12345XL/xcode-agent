import subprocess

from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime


def runtime():
    return SessionRuntime(default_command_registry())


def test_run_compileall_command(tmp_path):
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "mod.py").write_text("VALUE = 1\n", encoding="utf-8")

    result = runtime().run(
        "run.compileall",
        {"paths": ["pkg"]},
        workspace=tmp_path,
        cwd=tmp_path,
    )

    assert result.ok is True
    assert result.metadata["turn_id"].startswith("turn_")
    assert result.content["exit_code"] == 0


def test_run_pytest_command_success(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    result = runtime().run(
        "run.pytest",
        {"paths": ["tests"]},
        workspace=tmp_path,
        cwd=tmp_path,
    )

    assert result.ok is True
    assert result.content["exit_code"] == 0


def test_run_ruff_command_success(tmp_path):
    (tmp_path / "clean.py").write_text("VALUE = 1\n", encoding="utf-8")

    result = runtime().run(
        "run.ruff",
        {"paths": ["clean.py"]},
        workspace=tmp_path,
        cwd=tmp_path,
    )

    assert result.ok is True
    assert result.content["exit_code"] == 0


def test_run_pytest_failure_has_dotted_error_code(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_fail.py").write_text(
        "def test_fail():\n    raise AssertionError('expected failure')\n",
        encoding="utf-8",
    )

    result = runtime().run(
        "run.pytest",
        {"paths": ["tests"]},
        workspace=tmp_path,
        cwd=tmp_path,
    )

    assert result.ok is False
    assert result.metadata["error_code"] == "run.pytest.failed"
    assert result.metadata["turn_id"].startswith("turn_")
    assert result.content["command"][-1] == "tests"
    assert result.content["exit_code"] != 0
    assert "expected failure" in result.content["stdout"]
    assert result.content["stderr"] == ""


def test_git_diff_command_is_read_only(tmp_path):
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "tracked.txt").write_text("old\n", encoding="utf-8")
    subprocess.run(["git", "add", "tracked.txt"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=test@example.com",
            "-c",
            "user.name=Test",
            "commit",
            "-m",
            "init",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    (tmp_path / "tracked.txt").write_text("new\n", encoding="utf-8")

    result = runtime().run("git.diff", workspace=tmp_path, cwd=tmp_path)

    assert result.ok is True
    assert "-old" in result.content["stdout"]
    assert "+new" in result.content["stdout"]
