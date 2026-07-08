import json

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_state_doctor_detects_corrupted_state_files(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    checkpoint_dir = workspace.layout.checkpoints_dir / "run_1"
    checkpoint_dir.mkdir(parents=True)
    (checkpoint_dir / "checkpoint-0001.json").write_text("{bad", encoding="utf-8")
    (workspace.layout.traces_dir / "trace_1.jsonl").write_text(
        '{"ok": true}\n{bad\n',
        encoding="utf-8",
    )
    approval_dir = workspace.layout.state_dir / "approval"
    approval_dir.mkdir()
    (approval_dir / "approval_requests.json").write_text("{bad", encoding="utf-8")
    (workspace.layout.audit_dir / "patch_records.jsonl").write_text("{bad\n", encoding="utf-8")

    main(["state", "doctor", "--root", str(tmp_path), "--json"])
    output = json.loads(capsys.readouterr().out)

    problem_types = {problem["problem_type"] for problem in output["content"]["problems"]}
    assert output["ok"] is False
    assert "corrupted_checkpoint" in problem_types
    assert "corrupted_trace" in problem_types
    assert "corrupted_approval" in problem_types
    assert "corrupted_patch_audit" in problem_types


def test_state_doctor_passes_empty_initialized_workspace(tmp_path, capsys):
    Workspace.init(tmp_path)

    main(["state", "doctor", "--root", str(tmp_path), "--json"])
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert output["content"]["status"] == "PASS"
