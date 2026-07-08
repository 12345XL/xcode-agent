from xcode_agent.agent import AgentRuntime
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.editing import PatchAuditStore
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.llm import FakeLLMClient
from xcode_agent.planning import TaskPlan
from xcode_agent.skills import default_skill_registry
from xcode_agent.workspace.workspace import Workspace


def test_phase_d_chain_plan_skill_context_runtime_patch_and_validation(tmp_path):
    Workspace.init(tmp_path)
    (tmp_path / "XCODE.md").write_text("Use patch flow for edits.", encoding="utf-8")
    src_dir = tmp_path / "src"
    tests_dir = tmp_path / "tests"
    src_dir.mkdir()
    tests_dir.mkdir()
    target = src_dir / "app.py"
    target.write_text('def value():\n    return "bad"\n', encoding="utf-8")
    (tests_dir / "test_app.py").write_text(
        (
            "from pathlib import Path\n\n"
            "def test_value():\n"
            "    assert Path('src/app.py').read_text(encoding='utf-8').strip().endswith('\"ok\"')\n"
        ),
        encoding="utf-8",
    )
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="Fix pytest failure",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Run pytest to capture failure",
                "suggested_tools": ["run.pytest"],
                "required_context": ["pytest failure output"],
            },
            {
                "kind": "analyze",
                "description": "Inspect relevant files",
                "suggested_tools": ["git.diff"],
                "required_context": ["tests/test_app.py", "src/app.py"],
            },
            {
                "kind": "edit",
                "description": "Apply patch flow",
                "suggested_tools": ["patch.create", "patch.preview", "patch.apply"],
                "required_context": ["patch summary"],
            },
            {
                "kind": "verify",
                "description": "Run pytest and ruff",
                "suggested_tools": ["run.pytest", "run.ruff"],
                "required_context": ["validation output"],
            },
        ],
    )
    registry = default_skill_registry()
    selected_skills = [registry.get("pytest_fix"), registry.get("patch_edit")]
    assert all(selected_skills)
    sink = TestEventSink()
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(
            [
                '{"type":"call_tool","command_name":"run.pytest","args":{"paths":["tests"]}}',
                (
                    '{"type":"call_tool","command_name":"patch.create",'
                    '"args":{"path":"src/app.py",'
                    '"content":"def value():\\n    return \\"ok\\"\\n"}}'
                ),
                (
                    '{"type":"call_tool","command_name":"patch.preview",'
                    '"args":{"patch_id":"$last_patch_id"}}'
                ),
                (
                    '{"type":"call_tool","command_name":"patch.apply",'
                    '"args":{"patch_id":"$last_patch_id"}}'
                ),
                '{"type":"call_tool","command_name":"run.pytest","args":{"paths":["tests"]}}',
                '{"type":"call_tool","command_name":"run.ruff","args":{"paths":["src","tests"]}}',
                '{"type":"finish","final_message":"Phase D chain completed."}',
            ]
        ),
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus([sink])),
        max_steps=8,
    )

    result = runtime.run(
        "Fix pytest failure",
        workspace=tmp_path,
        plan=plan,
        selected_skills=selected_skills,  # type: ignore[list-item]
        use_context_v2=True,
    )

    assert result.status == "ok"
    assert target.read_text(encoding="utf-8") == 'def value():\n    return "ok"\n'
    command_names = [step.action.command_name for step in result.steps if step.action]
    assert command_names[:6] == [
        "run.pytest",
        "patch.create",
        "patch.preview",
        "patch.apply",
        "run.pytest",
        "run.ruff",
    ]
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.status == "error"
    assert result.steps[4].observation is not None
    assert result.steps[4].observation.status == "ok"
    assert PatchAuditStore(tmp_path).read_all()[-1].operation == "apply"
    assert result.metadata["plan_id"] == plan.plan_id
    assert result.metadata["context_bundle_id"]
    assert "planning.step.started" in sink.event_types()
    assert "context.v2.selected" in sink.event_types()
    assert "permission.allowed" in sink.event_types()
    assert "patch.applied" in sink.event_types()
