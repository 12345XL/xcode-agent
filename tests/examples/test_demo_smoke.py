import json
import shutil
import subprocess
import sys
from pathlib import Path

from xcode_agent.cli import main

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_ROOT = ROOT / "examples"
SECRET_SENTINEL = "sk-test-phase-f-secret-should-not-leak"
PLAN_RESPONSE = json.dumps(
    {
        "goal": "Inspect",
        "steps": [
            {
                "kind": "inspect",
                "description": "Inspect the workspace",
                "suggested_tools": [],
                "required_context": [],
                "success_criteria": ["workspace inspected"],
            }
        ],
    }
)


def _copy_demo(tmp_path: Path, name: str) -> Path:
    source = EXAMPLES_ROOT / name
    target = tmp_path / name
    shutil.copytree(source, target)
    return target


def _main_json(args: list[str], capsys) -> tuple[dict, str]:
    main(args)
    raw = capsys.readouterr().out
    return json.loads(raw), raw


def _review_and_apply(
    *,
    workspace: Path,
    relative_path: str,
    content_file: Path,
    capsys,
) -> tuple[dict, str]:
    outputs = []
    init, raw = _main_json(["init", str(workspace)], capsys)
    outputs.append(raw)
    assert init["ok"] is True
    patch, raw = _main_json(
        [
            "patch",
            "--root",
            str(workspace),
            "create",
            relative_path,
            "--content-file",
            str(content_file),
        ],
        capsys,
    )
    outputs.append(raw)
    assert patch["ok"] is True
    review, raw = _main_json(
        ["patch", "--root", str(workspace), "review", patch["content"]["patch_id"]],
        capsys,
    )
    outputs.append(raw)
    assert review["ok"] is True
    approval_id = review["content"]["approval"]["approval_id"]
    approved, raw = _main_json(
        ["approval", "--root", str(workspace), "approve", approval_id, "--apply"],
        capsys,
    )
    outputs.append(raw)
    assert approved["ok"] is True
    assert approved["content"]["applied"] is True
    return approved, "\n".join(outputs)


def test_patch_approval_demo_smoke_uses_fake_agent_and_approval_apply(
    tmp_path,
    capsys,
    monkeypatch,
):
    monkeypatch.setenv("OPENAI_API_KEY", SECRET_SENTINEL)
    demo = _copy_demo(tmp_path, "patch_approval_project")
    workspace = demo / "initial_state"
    expected = demo / "expected_result" / "app.py"

    _main_json(
        [
            "agent",
            "run",
            "Inspect the patch approval demo.",
            "--plan",
            "--root",
            str(workspace),
            "--model",
            "fake",
        ],
        capsys,
    )
    approved, raw = _review_and_apply(
        workspace=workspace,
        relative_path="app.py",
        content_file=expected,
        capsys=capsys,
    )

    assert (workspace / "app.py").read_text(encoding="utf-8") == expected.read_text(
        encoding="utf-8"
    )
    assert approved["content"]["tool_result"]["command_name"] == "patch.apply"
    assert SECRET_SENTINEL not in raw


def test_broken_pytest_demo_smoke_fixes_test_in_temp_copy(tmp_path, capsys):
    demo = _copy_demo(tmp_path, "broken_pytest_project")
    workspace = demo / "initial_state"
    expected = demo / "expected_result" / "calculator.py"

    before = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    assert before.returncode != 0

    _review_and_apply(
        workspace=workspace,
        relative_path="calculator.py",
        content_file=expected,
        capsys=capsys,
    )
    after = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )

    assert after.returncode == 0, after.stdout + after.stderr


def test_ruff_cleanup_demo_smoke_fixes_lint_in_temp_copy(tmp_path, capsys):
    demo = _copy_demo(tmp_path, "ruff_cleanup_project")
    workspace = demo / "initial_state"
    expected = demo / "expected_result" / "script.py"

    before = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "."],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    assert before.returncode != 0

    _review_and_apply(
        workspace=workspace,
        relative_path="script.py",
        content_file=expected,
        capsys=capsys,
    )
    after = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "."],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )

    assert after.returncode == 0, after.stdout + after.stderr


def test_docs_update_demo_smoke_applies_docs_patch(tmp_path, capsys):
    demo = _copy_demo(tmp_path, "docs_update_project")
    workspace = demo / "initial_state"
    expected = demo / "expected_result" / "README.md"

    _review_and_apply(
        workspace=workspace,
        relative_path="README.md",
        content_file=expected,
        capsys=capsys,
    )

    assert "## Usage" in (workspace / "README.md").read_text(encoding="utf-8")


def test_demo_eval_smoke_uses_temp_eval_state(tmp_path, capsys):
    demo = _copy_demo(tmp_path, "broken_pytest_project")
    eval_root = tmp_path / "eval_state"
    eval_root.mkdir()

    output, _raw = _main_json(
        [
            "eval",
            "--root",
            str(eval_root),
            "run",
            str(demo / "eval.json"),
            "--model",
            "fake",
            "--fake-response",
            PLAN_RESPONSE,
            "--fake-response",
            '{"type":"finish","final_message":"Done."}',
        ],
        capsys,
    )

    assert output["ok"] is True
    assert output["content"]["results"][0]["status"] == "passed"
    assert not (demo / "initial_state" / ".xcode").exists()
    assert not (demo / "initial_state" / ".xcode-agent").exists()
