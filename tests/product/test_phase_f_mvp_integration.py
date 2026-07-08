import json
from pathlib import Path

import xcode_agent.cli as cli_module
from xcode_agent.cli import main
from xcode_agent.config.init import TEMPLATE_MARKER

SECRET = "sk-test-phase-f-secret-should-not-leak"
PLAN_RESPONSE = json.dumps(
    {
        "goal": "Inspect workspace and finish",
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


def _run_cli(capsys, *args: object) -> tuple[dict, str]:
    main([str(arg) for arg in args])
    raw = capsys.readouterr().out
    return json.loads(raw), raw


def _workspace_files_text(root: Path) -> str:
    chunks: list[str] = []
    state_dir = root / ".xcode"
    if not state_dir.exists():
        return ""
    for path in state_dir.rglob("*"):
        if path.is_file():
            chunks.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(chunks)


def test_phase_f_mvp_happy_path_is_cli_readable_and_redacts_secrets(
    tmp_path,
    capsys,
    monkeypatch,
):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)

    class UnexpectedLiveClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("model check must stay offline unless --live is requested")

    monkeypatch.setattr(cli_module, "OpenAICompatibleLLMClient", UnexpectedLiveClient)

    raw_outputs: list[str] = []

    initialized, raw = _run_cli(capsys, "init", workspace)
    raw_outputs.append(raw)
    assert initialized["ok"] is True
    assert (workspace / "XCODE.md").is_file()
    assert (workspace / ".xcode-agent" / "config.toml").is_file()
    assert (workspace / ".xcode-agent" / "models.toml").is_file()

    fake_check, raw = _run_cli(capsys, "model", "--root", workspace, "check", "fake")
    raw_outputs.append(raw)
    assert fake_check["ok"] is True
    assert fake_check["content"]["profile"]["provider"] == "fake"
    assert fake_check["content"]["live"] is False

    default_check, raw = _run_cli(capsys, "model", "--root", workspace, "check", "default")
    raw_outputs.append(raw)
    assert default_check["ok"] is True
    assert default_check["content"]["api_key_present"] is True
    assert default_check["content"]["live"] is False

    agent_run, raw = _run_cli(
        capsys,
        "agent",
        "run",
        "Inspect workspace and finish.",
        "--root",
        workspace,
        "--plan",
        "--model",
        "fake",
        "--fake-response",
        PLAN_RESPONSE,
        "--fake-response",
        '{"type":"finish","final_message":"Phase F smoke complete."}',
    )
    raw_outputs.append(raw)
    assert agent_run["status"] == "ok"
    assert agent_run["final_message"] == "Phase F smoke complete."
    assert agent_run["metadata"]["plan_id"]
    assert agent_run["metadata"]["context_budget_report"]["used_chars"] > 0

    status, raw = _run_cli(capsys, "agent", "status", agent_run["run_id"], "--root", workspace)
    raw_outputs.append(raw)
    assert status["ok"] is True
    assert status["content"]["run_id"] == agent_run["run_id"]
    assert status["content"]["message_history_summary"]

    trace_list, raw = _run_cli(capsys, "trace", "--root", workspace, "list")
    raw_outputs.append(raw)
    assert trace_list["ok"] is True
    assert trace_list["content"]

    trace_show, raw = _run_cli(capsys, "trace", "--root", workspace, "show", agent_run["run_id"])
    raw_outputs.append(raw)
    assert trace_show["ok"] is True
    assert any(event["event_type"] == "agent.run.completed" for event in trace_show["content"])

    timeline, raw = _run_cli(capsys, "trace", "--root", workspace, "timeline", agent_run["run_id"])
    raw_outputs.append(raw)
    assert timeline["ok"] is True
    assert timeline["content"]

    suite_path = workspace / "phase_f_smoke_eval.json"
    suite_path.write_text(
        json.dumps(
            {
                "name": "phase_f_smoke",
                "cases": [
                    {
                        "name": "inspect",
                        "task": "Inspect workspace",
                        "assertions": ["final_status_ok", "context_budget_respected"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    eval_run, raw = _run_cli(
        capsys,
        "eval",
        "--root",
        workspace,
        "run",
        suite_path,
        "--model",
        "fake",
        "--fake-response",
        PLAN_RESPONSE,
        "--fake-response",
        '{"type":"finish","final_message":"Done."}',
    )
    raw_outputs.append(raw)
    assert eval_run["ok"] is True
    assert eval_run["content"]["results"][0]["status"] == "passed"

    eval_report, raw = _run_cli(
        capsys,
        "eval",
        "--root",
        workspace,
        "report",
        eval_run["content"]["eval_run_id"],
    )
    raw_outputs.append(raw)
    assert eval_report["ok"] is True
    assert eval_report["content"][0]["status"] == "passed"

    assert SECRET not in "\n".join(raw_outputs)
    assert SECRET not in _workspace_files_text(workspace)


def test_phase_f_approval_apply_is_audited_idempotent_and_conflict_safe(
    tmp_path,
    capsys,
):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _run_cli(capsys, "init", workspace)

    target = workspace / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    update = workspace / "updated.txt"
    update.write_text("value = 2\n", encoding="utf-8")

    patch, _raw = _run_cli(
        capsys,
        "patch",
        "--root",
        workspace,
        "create",
        "example.py",
        "--content-file",
        update,
    )
    patch_id = patch["content"]["patch_id"]
    review, _raw = _run_cli(capsys, "patch", "--root", workspace, "review", patch_id)
    approval_id = review["content"]["approval"]["approval_id"]

    approved, _raw = _run_cli(
        capsys,
        "approval",
        "--root",
        workspace,
        "approve",
        approval_id,
        "--apply",
    )
    assert approved["ok"] is True
    assert approved["content"]["applied"] is True
    assert approved["content"]["tool_result"]["command_name"] == "patch.apply"
    assert target.read_text(encoding="utf-8") == "value = 2\n"

    repeated, _raw = _run_cli(
        capsys,
        "approval",
        "--root",
        workspace,
        "approve",
        approval_id,
        "--apply",
    )
    assert repeated["ok"] is True
    assert repeated["content"]["already_applied"] is True
    assert repeated["content"]["tool_result"] is None

    conflict_update = workspace / "updated_conflict.txt"
    conflict_update.write_text("value = 3\n", encoding="utf-8")
    conflict_patch, _raw = _run_cli(
        capsys,
        "patch",
        "--root",
        workspace,
        "create",
        "example.py",
        "--content-file",
        conflict_update,
    )
    conflict_patch_id = conflict_patch["content"]["patch_id"]
    target.write_text("manual user edit\n", encoding="utf-8")

    conflict_review, _raw = _run_cli(
        capsys,
        "patch",
        "--root",
        workspace,
        "review",
        conflict_patch_id,
    )
    assert conflict_review["content"]["snapshot"]["conflict_risk"] == "base_changed"
    conflict_approval_id = conflict_review["content"]["approval"]["approval_id"]

    conflict_apply, _raw = _run_cli(
        capsys,
        "approval",
        "--root",
        workspace,
        "approve",
        conflict_approval_id,
        "--apply",
    )
    assert conflict_apply["ok"] is False
    assert conflict_apply["content"]["applied"] is False
    assert conflict_apply["metadata"]["error_code"] == "patch.conflict"
    assert target.read_text(encoding="utf-8") == "manual user edit\n"

    audit = workspace / ".xcode" / "audit" / "patch_records.jsonl"
    assert audit.is_file()
    audit_text = audit.read_text(encoding="utf-8")
    assert patch_id in audit_text
    assert conflict_patch_id in audit_text
    assert "patch.conflict" in audit_text


def test_phase_f_init_force_backs_up_user_guidance_and_preserves_unknown_files(
    tmp_path,
    capsys,
):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _run_cli(capsys, "init", workspace)

    source = workspace / "src" / "app.py"
    unknown = workspace / ".xcode-agent" / "custom.toml"
    source.parent.mkdir(parents=True)
    source.write_text("print('user code')\n", encoding="utf-8")
    unknown.write_text("user = true\n", encoding="utf-8")
    xcode = workspace / "XCODE.md"
    xcode.write_text("custom user guidance\n", encoding="utf-8")

    forced, _raw = _run_cli(capsys, "init", workspace, "--force")

    xcode_result = next(
        item
        for item in forced["content"]["product_init"]["files"]
        if item["path"].endswith("XCODE.md")
    )
    assert xcode_result["status"] == "backed_up_and_overwritten"
    backup = Path(xcode_result["backup_path"])
    assert backup.read_text(encoding="utf-8") == "custom user guidance\n"
    assert TEMPLATE_MARKER in xcode.read_text(encoding="utf-8")
    assert source.read_text(encoding="utf-8") == "print('user code')\n"
    assert unknown.read_text(encoding="utf-8") == "user = true\n"
