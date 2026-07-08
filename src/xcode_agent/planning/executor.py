from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from xcode_agent.agent.actions import AgentTask
from xcode_agent.agent.result import AgentRunResult
from xcode_agent.planning.models import PlanStatus, PlanStepStatus, TaskPlan

if TYPE_CHECKING:
    from xcode_agent.skills.model import Skill


@dataclass(frozen=True)
class PlanExecutionResult:
    plan: TaskPlan
    agent_result: AgentRunResult
    agent_run_results: list[AgentRunResult] = field(default_factory=list)
    failed_step_id: str | None = None
    error_code: str | None = None
    final_message: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class PlanExecutor:
    """Thin planned-run adapter around AgentRuntime.

    The executor intentionally does not run tools. It delegates execution to
    AgentRuntime so SessionRuntime, PermissionPipeline, and patch commands stay
    on the existing Phase B/C path.
    """

    def __init__(self, agent_runtime) -> None:
        self.agent_runtime = agent_runtime

    def execute(
        self,
        task: str | AgentTask,
        *,
        plan: TaskPlan,
        selected_skills: list[Skill] | None = None,
        workspace=None,
        cwd=None,
        use_context_v2: bool = True,
    ) -> PlanExecutionResult:
        self._emit(
            "planning.plan.requested",
            plan.plan_id,
            {"plan_id": plan.plan_id, "task_id": plan.task_id, "status": plan.status.value},
        )
        running_plan = plan.with_status(PlanStatus.RUNNING)
        self._emit(
            "planning.plan.parsed",
            plan.plan_id,
            {
                "plan_id": running_plan.plan_id,
                "task_id": running_plan.task_id,
                "status": running_plan.status.value,
                "step_count": len(running_plan.steps),
            },
        )
        current_plan = running_plan
        agent_results: list[AgentRunResult] = []
        executed_step_ids: list[str] = []

        for step in running_plan.steps:
            current_plan = current_plan.with_step_status(step.step_id, PlanStepStatus.RUNNING)
            current_step = self._step_by_id(current_plan, step.step_id)
            self._emit(
                "planning.step.started",
                plan.plan_id,
                {
                    "plan_id": plan.plan_id,
                    "task_id": plan.task_id,
                    "step_id": step.step_id,
                    "status": PlanStepStatus.RUNNING.value,
                },
            )
            step_result = self.agent_runtime.run(
                self._step_task(task, current_step),
                workspace=workspace,
                cwd=cwd,
                plan=replace(current_plan, steps=[current_step]),
                selected_skills=selected_skills or [],
                use_context_v2=use_context_v2,
            )
            agent_results.append(step_result)
            executed_step_ids.append(step.step_id)
            if step_result.status != "ok":
                failed_plan = current_plan.with_status(PlanStatus.FAILED).with_step_status(
                    step.step_id,
                    PlanStepStatus.FAILED,
                )
                self._emit(
                    "planning.step.failed",
                    plan.plan_id,
                    {
                        "plan_id": plan.plan_id,
                        "task_id": plan.task_id,
                        "step_id": step.step_id,
                        "status": PlanStepStatus.FAILED.value,
                        "error_code": step_result.metadata.get("error_code")
                        or "planning.step_failed",
                    },
                )
                self._emit(
                    "planning.plan.failed",
                    plan.plan_id,
                    {
                        "plan_id": plan.plan_id,
                        "task_id": plan.task_id,
                        "status": PlanStatus.FAILED.value,
                        "failed_step_id": step.step_id,
                        "error_code": "planning.step_failed",
                    },
                )
                return PlanExecutionResult(
                    plan=failed_plan,
                    agent_result=step_result,
                    agent_run_results=agent_results,
                    failed_step_id=step.step_id,
                    error_code="planning.step_failed",
                    final_message=step_result.final_message,
                    metadata={
                        "plan_id": failed_plan.plan_id,
                        "run_id": step_result.run_id,
                        "executed_plan_step_ids": executed_step_ids,
                        "failed_step_id": step.step_id,
                        "plan_status": failed_plan.status.value,
                    },
                )

            current_plan = current_plan.with_step_status(step.step_id, PlanStepStatus.COMPLETED)
            self._emit(
                "planning.step.completed",
                plan.plan_id,
                {
                    "plan_id": plan.plan_id,
                    "task_id": plan.task_id,
                    "step_id": step.step_id,
                    "status": PlanStepStatus.COMPLETED.value,
                },
            )

        completed_plan = current_plan.with_status(PlanStatus.COMPLETED)
        final_result = agent_results[-1]
        return PlanExecutionResult(
            plan=completed_plan,
            agent_result=final_result,
            agent_run_results=agent_results,
            final_message=final_result.final_message,
            metadata={
                "plan_id": completed_plan.plan_id,
                "run_id": final_result.run_id,
                "executed_plan_step_ids": executed_step_ids,
                "failed_step_id": None,
                "plan_status": completed_plan.status.value,
            },
        )

    def _step_task(self, task: str | AgentTask, step) -> AgentTask:
        base_text = task.text if isinstance(task, AgentTask) else str(task)
        workspace = task.workspace if isinstance(task, AgentTask) else None
        return AgentTask.create(
            (
                f"{base_text}\n\n"
                f"Current plan step {step.index}: [{step.kind}] {step.description}\n"
                f"Suggested tools: {', '.join(step.suggested_tools)}\n"
                f"Required context: {', '.join(step.required_context)}\n"
                f"Success criteria: {', '.join(step.success_criteria)}"
            ),
            workspace=workspace,
            metadata={"parent_task_id": task.task_id if isinstance(task, AgentTask) else None},
        )

    def _step_by_id(self, plan: TaskPlan, step_id: str):
        for step in plan.steps:
            if step.step_id == step_id:
                return step
        raise ValueError(f"Plan step not found: {step_id}")

    def _emit(self, event_type: str, turn_id: str, payload: dict[str, Any]) -> None:
        event_bus = getattr(self.agent_runtime, "event_bus", None)
        if event_bus is None:
            return
        event_bus.emit(
            event_type,
            turn_id=turn_id,
            source="planning.executor",
            payload=payload,
        )
