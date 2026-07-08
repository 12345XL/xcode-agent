from xcode_agent.agent import AgentRuntime, CheckpointStore
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.llm import FakeLLMClient
from xcode_agent.planning import TaskPlan
from xcode_agent.skills import default_skill_registry
from xcode_agent.workspace.workspace import Workspace


def test_agent_runtime_accepts_plan_skills_and_context_v2(tmp_path):
    (tmp_path / "XCODE.md").write_text("Always use patch flow.", encoding="utf-8")
    Workspace.init(tmp_path)
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="Fix pytest",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Inspect pytest output",
                "suggested_tools": ["run.pytest"],
                "required_context": ["pytest output"],
            }
        ],
    )
    skill = default_skill_registry().get("pytest_fix")
    assert skill is not None
    sink = TestEventSink()
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}']),
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus([sink])),
    )

    result = runtime.run(
        "Fix pytest",
        workspace=tmp_path,
        plan=plan,
        selected_skills=[skill],
        use_context_v2=True,
    )
    checkpoint = CheckpointStore(tmp_path).load_latest(result.run_id)

    assert result.status == "ok"
    assert result.metadata["plan_id"] == plan.plan_id
    assert result.metadata["selected_skill_ids"] == [skill.skill_id]
    assert result.metadata["context_bundle_id"]
    assert checkpoint is not None
    assert checkpoint.metadata["plan_id"] == plan.plan_id
    assert checkpoint.metadata["context_bundle_id"] == result.metadata["context_bundle_id"]
    assert "Task Plan" in runtime.llm_client.requests[0].messages[0].content
    assert "Skill: pytest_fix" in runtime.llm_client.requests[0].messages[0].content
    assert "planning.plan.generated" in sink.event_types()
    assert "skill.matched" in sink.event_types()
    assert "context.v2.selected" in sink.event_types()
    assert "planning.step.completed" in sink.event_types()
