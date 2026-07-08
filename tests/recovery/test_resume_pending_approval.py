import json

from tests.approval.helpers import create_patch

from xcode_agent.cli import main

from .test_interrupted_run_status import _create_interrupted_run


def test_resume_keeps_pending_approval_and_does_not_apply_patch(tmp_path, capsys):
    target, patch_id = create_patch(tmp_path)
    main(["patch", "--root", str(tmp_path), "review", patch_id])
    approval_id = json.loads(capsys.readouterr().out)["content"]["approval"]["approval_id"]
    run_id = _create_interrupted_run(tmp_path, pending_patch_ids=[patch_id])

    main(["run", "resume", run_id, "--root", str(tmp_path)])
    output = json.loads(capsys.readouterr().out)

    pending = output["content"]["resume_check"]["pending_approvals"]
    assert output["ok"] is True
    assert pending[0]["approval_id"] == approval_id
    assert target.read_text(encoding="utf-8") == "value = 1\n"
