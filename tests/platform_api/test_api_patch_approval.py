from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.platform_api import LocalPlatformAPI
from xcode_agent.workspace.workspace import Workspace


def test_patch_approval_route_creates_decision_and_applies_through_runtime(tmp_path):
    Workspace.init(tmp_path)
    target = tmp_path / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    runtime = SessionRuntime(default_command_registry())
    patch = runtime.run(
        "patch.create",
        {"path": "example.py", "content": "value = 2\n"},
        workspace=tmp_path,
        cwd=tmp_path,
    )
    api = LocalPlatformAPI(root=tmp_path)
    workspace_record = api.handle("POST", "/workspaces", {"root": str(tmp_path)}).content

    response = api.handle(
        "POST",
        f"/patches/{patch.content['patch_id']}/approve",
        {
            "workspace_id": workspace_record["workspace_id"],
            "apply": True,
            "reason": "phase e acceptance fix test",
        },
    )

    assert response.ok is True
    assert response.content["decision"] == "approved"
    assert response.content["applied"] is True
    assert response.content["tool_result"]["ok"] is True
    assert response.content["tool_result"]["command_name"] == "patch.apply"
    assert target.read_text(encoding="utf-8") == "value = 2\n"
    approval_id = response.content["approval_id"]
    assert api.routes.approval_store.get_decision(approval_id).decision == "approved"
    event_types = {event["event_type"] for event in response.content["events"]}
    assert "permission.requested" in event_types
    assert "permission.allowed" in event_types
    assert "patch.apply.started" in event_types
    assert "patch.applied" in event_types


def test_patch_approval_route_rejects_unknown_patch(tmp_path):
    Workspace.init(tmp_path)
    api = LocalPlatformAPI(root=tmp_path)

    response = api.handle(
        "POST",
        "/patches/patch_missing/approve",
        {"workspace": str(tmp_path), "apply": True},
    )

    assert response.ok is False
    assert response.metadata["error_code"] == "patch.not_found"
    assert api.routes.approval_store.list_decisions() == []
