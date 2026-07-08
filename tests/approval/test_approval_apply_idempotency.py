import json

import xcode_agent.approval.workflow as workflow
from xcode_agent.approval import ApprovalRequest, approval_store_for
from xcode_agent.cli import main
from xcode_agent.editing.audit import PatchAuditStore
from xcode_agent.workspace.workspace import Workspace

from .helpers import create_patch


def test_approval_approve_apply_is_idempotent_after_applied(tmp_path, capsys):
    target, patch_id = create_patch(tmp_path)
    main(["patch", "--root", str(tmp_path), "review", patch_id])
    approval_id = json.loads(capsys.readouterr().out)["content"]["approval"]["approval_id"]
    main(["approval", "--root", str(tmp_path), "approve", approval_id, "--apply"])
    first = json.loads(capsys.readouterr().out)

    main(["approval", "--root", str(tmp_path), "approve", approval_id, "--apply"])
    second = json.loads(capsys.readouterr().out)

    apply_records = [
        record
        for record in PatchAuditStore(tmp_path).read_all()
        if record.patch_id == patch_id and record.operation == "apply" and record.status == "ok"
    ]
    assert first["ok"] is True
    assert second["ok"] is True
    assert second["content"]["already_applied"] is True
    assert target.read_text(encoding="utf-8") == "value = 2\n"
    assert len(apply_records) == 1


def test_approval_deny_after_approved_fails_safely(tmp_path, capsys):
    _target, patch_id = create_patch(tmp_path)
    main(["patch", "--root", str(tmp_path), "review", patch_id])
    approval_id = json.loads(capsys.readouterr().out)["content"]["approval"]["approval_id"]
    main(["approval", "--root", str(tmp_path), "approve", approval_id])
    capsys.readouterr()

    main(["approval", "--root", str(tmp_path), "deny", approval_id])
    denied = json.loads(capsys.readouterr().out)

    assert denied["ok"] is False
    assert denied["metadata"]["error_code"] == "approval.already_approved"


def test_approval_approve_apply_missing_patch_id_fails_safely(tmp_path):
    Workspace.init(tmp_path)
    request = ApprovalRequest.create(
        operation="external_tool",
        risk_level="high",
        command_name="external.run",
        patch_id=None,
    )
    approval_store_for(tmp_path).save_request(request)

    response = workflow.approve_request(tmp_path, request.approval_id, apply=True)

    assert response["ok"] is False
    assert response["metadata"]["error_code"] == "approval.missing_patch_id"
