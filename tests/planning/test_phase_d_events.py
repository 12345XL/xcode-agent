from xcode_agent.agent import AgentActionParser, AgentRuntime
from xcode_agent.commands import default_command_registry
from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.llm import FakeLLMClient
from xcode_agent.planning import FakePlanner, TaskPlan
from xcode_agent.workspace.workspace import Workspace


class SoftFailCommand(Command):
    name = "test.soft_fail"
    description = "Return a failed command result for event tests."

    def execute(self, event_stream=None, **kwargs):
        return CommandResult(
            ok=False,
            content={"ok": False},
            metadata={"error_code": "test.soft_failed"},
        )


def test_run_planned_emits_phase_d_planning_skill_and_context_events(tmp_path):
    Workspace.init(tmp_path)
    (tmp_path / "XCODE.md").write_text("Use patch flow.", encoding="utf-8")
    sink = TestEventSink()
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}']),
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus([sink])),
    )

    result = runtime.run_planned(
        "Fix pytest failure safely",
        workspace=tmp_path,
        planner=FakePlanner(),
    )

    assert result.status == "ok"
    event_types = sink.event_types()
    assert "planning.plan.requested" in event_types
    assert "planning.plan.generated" in event_types
    assert "planning.plan.parsed" in event_types
    assert "skill.match.requested" in event_types
    assert "skill.matched" in event_types
    assert "context.v2.selected" in event_types
    assert "context.v2.compressed" in event_types
    assert "context.v2.budget_applied" in event_types


def test_run_planned_emits_plan_failed_when_planner_fails(tmp_path):
    Workspace.init(tmp_path)
    sink = TestEventSink()
    runtime = AgentRuntime(
        llm_client=FakeLLMClient([]),
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus([sink])),
    )

    result = runtime.run_planned(
        "Inspect workspace",
        workspace=tmp_path,
        planner=FakePlanner(fail_when_empty=True),
    )

    assert result.status == "error"
    assert result.metadata["error_code"] == "planning.fake_planner_empty"
    assert "planning.plan.failed" in sink.event_types()


def test_agent_runtime_emits_plan_step_failed_for_failed_tool_result(tmp_path):
    Workspace.init(tmp_path)
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="Run failing tool",
        step_specs=[
            {
                "kind": "verify",
                "description": "Run the failing test command",
                "suggested_tools": ["test.soft_fail"],
            }
        ],
    )
    registry = CommandRegistry()
    registry.register(SoftFailCommand())
    sink = TestEventSink()
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(
            ['{"type":"call_tool","command_name":"test.soft_fail","args":{}}']
        ),
        session_runtime=SessionRuntime(registry, event_bus=EventBus([sink])),
        action_parser=AgentActionParser(["test.soft_fail"]),
        max_steps=1,
    )

    result = runtime.run("Run failing tool", workspace=tmp_path, plan=plan)

    assert result.status == "error"
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.error_code == "test.soft_failed"
    assert "planning.step.failed" in sink.event_types()
