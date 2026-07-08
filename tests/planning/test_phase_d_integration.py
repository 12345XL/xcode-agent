from xcode_agent.agent import AgentRuntime
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.llm import FakeLLMClient
from xcode_agent.planning import FakePlanner, PlanRequest, TaskPlan
from xcode_agent.skills import default_skill_registry
from xcode_agent.workspace.workspace import Workspace


def test_phase_d_planner_skill_context_runtime_integration(tmp_path):
    Workspace.init(tmp_path)
    (tmp_path / "XCODE.md").write_text("Use patch flow.", encoding="utf-8")
    task_text = "Fix pytest failure"
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}']),
        session_runtime=SessionRuntime(
            default_command_registry(),
            event_bus=EventBus([TestEventSink()]),
        ),
    )
    task = runtime._normalize_task(task_text, tmp_path)
    plan = TaskPlan.from_parts(
        task_id=task.task_id,
        goal=task_text,
        step_specs=[
            {
                "kind": "inspect",
                "description": "Run pytest",
                "suggested_tools": ["run.pytest"],
                "required_context": ["pytest output"],
            }
        ],
    )
    planner = FakePlanner([plan])
    registry = default_skill_registry()

    request = PlanRequest.create(
        task=task,
        available_commands=[command.name for command in default_command_registry().list()],
        selected_skills=registry.match(task_text),
    )
    response = planner.create_plan(request)
    result = runtime.run(
        task,
        workspace=tmp_path,
        plan=response.plan,
        selected_skills=registry.match(task_text, plan=response.plan),
        use_context_v2=True,
    )

    assert response.status == "ok"
    assert result.status == "ok"
    assert result.metadata["plan_id"] == plan.plan_id
    assert result.metadata["selected_skill_ids"]
    assert result.metadata["context_budget_report"]["used_chars"] > 0
