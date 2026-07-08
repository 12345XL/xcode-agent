from xcode_agent.agent import AgentRuntime
from xcode_agent.agent.result import AgentRunResult
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.llm import FakeLLMClient
from xcode_agent.planning import PlanExecutor, TaskPlan
from xcode_agent.workspace.workspace import Workspace


class StubAgentRuntime:
    def __init__(self, statuses):
        self.statuses = list(statuses)
        self.calls = []
        self.event_bus = EventBus([TestEventSink()])

    @property
    def sink(self):
        return self.event_bus._sinks[0]

    def run(self, task, **kwargs):
        self.calls.append({"task": task, **kwargs})
        status = self.statuses.pop(0)
        return AgentRunResult(
            run_id=f"run_{len(self.calls)}",
            task_id=getattr(task, "task_id", "task_stub"),
            status=status,
            final_message=f"{status} result",
            steps=[],
            metadata={"error_code": "agent.failed"} if status != "ok" else {},
        )


def _two_step_plan():
    return TaskPlan.from_parts(
        task_id="task_1",
        goal="Inspect and verify",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Inspect workspace",
                "suggested_tools": ["workspace.info"],
            },
            {
                "kind": "verify",
                "description": "Verify workspace",
                "suggested_tools": ["tool.list"],
            },
        ],
    )


def test_plan_executor_delegates_to_agent_runtime(tmp_path):
    Workspace.init(tmp_path)
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="Inspect",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Inspect workspace",
                "suggested_tools": ["workspace.info"],
            }
        ],
    )
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}'])
    )

    result = PlanExecutor(runtime).execute("Inspect", plan=plan, workspace=tmp_path)

    assert result.agent_result.status == "ok"
    assert result.plan.status.value == "completed"
    assert result.plan.steps[0].status.value == "completed"
    assert result.metadata["plan_id"] == plan.plan_id


def test_plan_executor_executes_steps_in_order_and_emits_events():
    runtime = StubAgentRuntime(["ok", "ok"])
    plan = _two_step_plan()

    result = PlanExecutor(runtime).execute("Inspect", plan=plan)

    assert result.plan.status.value == "completed"
    assert [step.status.value for step in result.plan.steps] == ["completed", "completed"]
    assert len(runtime.calls) == 2
    assert runtime.calls[0]["plan"].steps[0].step_id == plan.steps[0].step_id
    assert runtime.calls[1]["plan"].steps[0].step_id == plan.steps[1].step_id
    assert result.metadata["executed_plan_step_ids"] == [
        plan.steps[0].step_id,
        plan.steps[1].step_id,
    ]
    event_types = runtime.sink.event_types()
    assert "planning.plan.requested" in event_types
    assert "planning.plan.parsed" in event_types
    assert event_types.count("planning.step.started") == 2
    assert event_types.count("planning.step.completed") == 2


def test_plan_executor_stops_on_first_failed_step_and_emits_failed_event():
    runtime = StubAgentRuntime(["error", "ok"])
    plan = _two_step_plan()

    result = PlanExecutor(runtime).execute("Inspect", plan=plan)

    assert result.plan.status.value == "failed"
    assert result.plan.steps[0].status.value == "failed"
    assert result.plan.steps[1].status.value == "pending"
    assert len(runtime.calls) == 1
    assert result.failed_step_id == plan.steps[0].step_id
    assert result.error_code == "planning.step_failed"
    assert result.metadata["failed_step_id"] == plan.steps[0].step_id
    event_types = runtime.sink.event_types()
    assert "planning.step.failed" in event_types
    assert "planning.plan.failed" in event_types
