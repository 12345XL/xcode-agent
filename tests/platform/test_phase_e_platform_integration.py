import sys

from xcode_agent.approval import ApprovalPolicy
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.editing.audit import PatchAuditStore
from xcode_agent.evals import EvalCase, EvalRunner, EvalSuite
from xcode_agent.llm import FakeLLMClient
from xcode_agent.observability import TimelineBuilder, TraceExplorer
from xcode_agent.planning import FakePlanner
from xcode_agent.platform import PlatformConfig
from xcode_agent.platform_api import LocalPlatformAPI
from xcode_agent.sandbox import LocalSandboxRunner, SandboxRunRequest, default_sandbox_profiles
from xcode_agent.storage.trace_store import TraceStore
from xcode_agent.workspace.manager import WorkspaceManager
from xcode_agent.workspace.workspace import Workspace


def test_phase_e_platform_integration(tmp_path):
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    workspace = Workspace.init(project)
    manager = WorkspaceManager.for_root(registry_root)
    record = manager.register(project)
    config = PlatformConfig.default()
    sandbox_result = LocalSandboxRunner().run(
        SandboxRunRequest(
            command=[sys.executable, "-c", "print('ok')"],
            cwd=project,
            profile=default_sandbox_profiles()["test_runner"],
        )
    )
    approval = ApprovalPolicy().evaluate(
        operation="patch.apply",
        command_name="patch.apply",
        patch_id="patch_1",
    )
    eval_results = EvalRunner(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}']),
        planner=FakePlanner(),
    ).run_suite(
        EvalSuite.create(
            name="integration",
            cases=[
                EvalCase.create(
                    name="inspect",
                    task="Inspect",
                    workspace_fixture=str(project),
                    assertions=["final_status_ok", "plan_created"],
                )
            ],
        )
    )
    stream = TraceStore(workspace.layout.traces_dir).open_stream()
    stream.emit("agent.run.completed", {"run_id": eval_results[0].run_id})
    timeline = TimelineBuilder(TraceExplorer(project)).build(stream.runtime_ids.trace_id)

    assert record.root == project.resolve()
    assert config.api["host"] == "127.0.0.1"
    assert sandbox_result.ok is True
    assert approval.status == "pending"
    assert eval_results[0].status == "passed"
    assert [item["event_type"] for item in timeline][-1] == "agent.run.completed"


def test_phase_e_approve_then_patch_apply_flow(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    Workspace.init(project)
    target = project / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    runtime = SessionRuntime(default_command_registry())
    patch = runtime.run(
        "patch.create",
        {"path": "example.py", "content": "value = 2\n"},
        workspace=project,
        cwd=project,
    )
    preview = runtime.run(
        "patch.preview",
        {"patch_id": patch.content["patch_id"]},
        workspace=project,
        cwd=project,
    )
    approval = ApprovalPolicy().evaluate(
        operation="patch.apply",
        command_name="patch.apply",
        patch_id=patch.content["patch_id"],
    )
    api = LocalPlatformAPI(root=project)
    workspace_record = api.handle("POST", "/workspaces", {"root": str(project)}).content

    response = api.handle(
        "POST",
        f"/patches/{patch.content['patch_id']}/approve",
        {
            "workspace_id": workspace_record["workspace_id"],
            "apply": True,
            "reason": "full platform integration acceptance proof",
        },
    )

    assert patch.ok is True
    assert preview.ok is True
    assert approval.status == "pending"
    assert response.ok is True
    assert response.content["decision"] == "approved"
    assert response.content["applied"] is True
    assert response.content["tool_result"]["command_name"] == "patch.apply"
    assert target.read_text(encoding="utf-8") == "value = 2\n"
    audit_records = PatchAuditStore(project).read_all()
    assert any(record.patch_id == patch.content["patch_id"] for record in audit_records)
    event_types = [event["event_type"] for event in response.content["events"]]
    assert "permission.requested" in event_types
    assert "permission.allowed" in event_types
    assert "patch.apply.started" in event_types
    assert "patch.applied" in event_types
