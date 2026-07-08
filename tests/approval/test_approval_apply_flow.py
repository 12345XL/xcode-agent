import json

import xcode_agent.approval.workflow as workflow
from xcode_agent.approval import ApprovalRequest, approval_store_for
from xcode_agent.cli import main
from xcode_agent.editing.audit import PatchAuditStore
from xcode_agent.workspace.workspace import Workspace

from .helpers import create_patch


def test_approval_approve_apply_updates_file_and_audits(tmp_path, capsys):
    target, patch_id = create_patch(tmp_path)
    main(["patch", "--root", str(tmp_path), "review", patch_id])
    approval_id = json.loads(capsys.readouterr().out)["content"]["approval"]["approval_id"]

    main(["approval", "--root", str(tmp_path), "approve", approval_id, "--apply"])
    approved = json.loads(capsys.readouterr().out)

    assert approved["ok"] is True
    assert approved["content"]["applied"] is True
    assert approved["content"]["tool_result"]["command_name"] == "patch.apply"
    assert target.read_text(encoding="utf-8") == "value = 2\n"
    assert any(record.patch_id == patch_id for record in PatchAuditStore(tmp_path).read_all())


def test_approval_approve_without_apply_leaves_workspace_unchanged(tmp_path, capsys):
    target, patch_id = create_patch(tmp_path)
    main(["patch", "--root", str(tmp_path), "review", patch_id])
    approval_id = json.loads(capsys.readouterr().out)["content"]["approval"]["approval_id"]

    main(["approval", "--root", str(tmp_path), "approve", approval_id])
    approved = json.loads(capsys.readouterr().out)

    assert approved["ok"] is True
    assert approved["content"]["applied"] is False
    assert target.read_text(encoding="utf-8") == "value = 1\n"


def test_approval_approve_apply_delegates_to_session_runtime(monkeypatch, tmp_path):
    calls = []
    Workspace.init(tmp_path)
    request = ApprovalRequest.create(
        operation="patch.apply",
        risk_level="high",
        command_name="patch.apply",
        patch_id="patch_1",
    )
    approval_store_for(tmp_path).save_request(request)

    class FakeToolResult:
        name = "patch.apply"
        ok = True
        content = {"patch_id": "patch_1", "status": "applied"}
        metadata = {}

    class FakeSessionRuntime:
        def __init__(self, *args, **kwargs):
            return None

        def run(self, command_name, user_input=None, **kwargs):
            calls.append((command_name, user_input, kwargs))
            return FakeToolResult()

    monkeypatch.setattr(workflow, "SessionRuntime", FakeSessionRuntime)

    result = workflow.approve_request(tmp_path, request.approval_id, apply=True)

    assert result["ok"] is True
    assert [call[0] for call in calls] == ["patch.apply"]
    assert calls[0][2]["metadata"]["approval_id"] == request.approval_id
