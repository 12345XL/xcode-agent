import time
from dataclasses import dataclass

from xcode_agent.agent.result import AgentRunResult
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.planning import TaskPlan
from xcode_agent.planning.dag_executor import DagPlanExecutor


@dataclass
class RuntimeCall:
    step_key: str
    execution_mode: str


class StubDagRuntime:
    def __init__(self, statuses=None, delay: float = 0.0):
        self.statuses = list(statuses or [])
        self.delay = delay
        self.calls: list[RuntimeCall] = []
        self.event_bus = EventBus([TestEventSink()])

    @property
    def sink(self):
        return self.event_bus._sinks[0]

    def run(self, task, **kwargs):
        if self.delay:
            time.sleep(self.delay)
        plan = kwargs["plan"]
        step = plan.steps[0]
        self.calls.append(RuntimeCall(step.step_key, kwargs["execution_mode"]))
        status = self.statuses.pop(0) if self.statuses else "ok"
        return AgentRunResult(
            run_id=f"run_{len(self.calls)}",
            task_id=getattr(task, "task_id", "task_stub"),
            status=status,
            final_message=f"{step.step_key} {status}",
            steps=[],
            metadata={"error_code": "agent.failed"} if status != "ok" else {},
        )


def test_dag_executor_runs_independent_read_only_nodes_before_dependent_node():
    runtime = StubDagRuntime()
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="DAG",
        step_specs=[
            {
                "key": "inspect_a",
                "kind": "inspect",
                "description": "Inspect A",
                "metadata": {"depends_on_declared": True},
            },
            {
                "key": "inspect_b",
                "kind": "analyze",
                "description": "Inspect B",
                "metadata": {"depends_on_declared": True},
            },
            {
                "key": "verify",
                "kind": "verify",
                "description": "Verify",
                "depends_on": ["inspect_a", "inspect_b"],
                "metadata": {"depends_on_declared": True},
            },
        ],
    )

    result = DagPlanExecutor(runtime).execute("run dag", plan=plan)

    assert result.status == "ok"
    assert [call.step_key for call in runtime.calls[:2]] == ["inspect_a", "inspect_b"]
    assert runtime.calls[2].step_key == "verify"
    assert {call.execution_mode for call in runtime.calls} == {"read_only"}
    assert result.plan.status.value == "completed"
    assert "planning.dag.frontier_selected" in runtime.sink.event_types()
    assert "planning.dag.completed" in runtime.sink.event_types()


def test_dag_executor_serializes_write_nodes_even_when_runnable():
    runtime = StubDagRuntime()
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="DAG",
        step_specs=[
            {
                "key": "edit_a",
                "kind": "edit",
                "description": "Edit A",
                "metadata": {"depends_on_declared": True},
            },
            {
                "key": "edit_b",
                "kind": "edit",
                "description": "Edit B",
                "metadata": {"depends_on_declared": True},
            },
        ],
    )

    result = DagPlanExecutor(runtime).execute("run dag", plan=plan)

    assert result.status == "ok"
    assert [call.step_key for call in runtime.calls] == ["edit_a", "edit_b"]
    assert [call.execution_mode for call in runtime.calls] == ["write", "write"]


def test_dag_executor_fail_fast_skips_pending_nodes():
    runtime = StubDagRuntime(["error", "ok"])
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="DAG",
        step_specs=[
            {
                "key": "inspect",
                "kind": "inspect",
                "description": "Inspect",
                "metadata": {"depends_on_declared": True},
            },
            {
                "key": "verify",
                "kind": "verify",
                "description": "Verify",
                "depends_on": ["inspect"],
                "metadata": {"depends_on_declared": True},
            },
        ],
    )

    result = DagPlanExecutor(runtime).execute("run dag", plan=plan)

    assert result.status == "error"
    assert result.failed_step_ids == [plan.steps[0].step_id]
    assert result.skipped_step_ids == [plan.steps[1].step_id]
    assert [step.status.value for step in result.plan.steps] == ["failed", "skipped"]
    assert "planning.dag.node.failed" in runtime.sink.event_types()
    assert "planning.dag.node.skipped" in runtime.sink.event_types()
