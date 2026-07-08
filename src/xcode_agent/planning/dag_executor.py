from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from xcode_agent.core.ids import new_id
from xcode_agent.planning.models import PlanStatus, PlanStep, PlanStepStatus, TaskPlan

if TYPE_CHECKING:
    from xcode_agent.agent.actions import AgentTask
    from xcode_agent.agent.result import AgentRunResult
    from xcode_agent.skills.model import Skill


WRITE_COMMANDS = frozenset(
    {
        "patch.create",
        "patch.apply",
        "patch.rollback",
        "init",
    }
)
READ_ONLY_STEP_KINDS = frozenset({"inspect", "analyze", "verify", "summarize"})


@dataclass(frozen=True)
class DagExecutionResult:
    plan: TaskPlan
    agent_run_results: list[AgentRunResult] = field(default_factory=list)
    completed_step_ids: list[str] = field(default_factory=list)
    failed_step_ids: list[str] = field(default_factory=list)
    skipped_step_ids: list[str] = field(default_factory=list)
    final_message: str = ""
    status: str = "ok"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_agent_result(self, *, task_id: str) -> AgentRunResult:
        from xcode_agent.agent.result import AgentRunResult

        steps = [step for result in self.agent_run_results for step in result.steps]
        return AgentRunResult(
            run_id=str(self.metadata.get("dag_run_id") or new_id("dagrun")),
            task_id=task_id,
            status="ok" if self.status == "ok" else "error",
            final_message=self.final_message,
            steps=steps,
            metadata={
                "plan_id": self.plan.plan_id,
                "plan_status": self.plan.status.value,
                "completed_step_ids": self.completed_step_ids,
                "failed_step_ids": self.failed_step_ids,
                "skipped_step_ids": self.skipped_step_ids,
                **self.metadata,
            },
        )


class DagPlanExecutor:
    """Safe DAG scheduler around AgentRuntime.

    The scheduler never executes tools directly. Each node is delegated to
    AgentRuntime so SessionRuntime, PermissionPipeline, locks, and patch flow
    remain the only side-effect path.
    """

    def __init__(self, agent_runtime, *, max_parallel_read_only: int = 2) -> None:
        self.agent_runtime = agent_runtime
        self.max_parallel_read_only = max(1, max_parallel_read_only)

    def execute(
        self,
        task: str | AgentTask,
        *,
        plan: TaskPlan,
        selected_skills: list[Skill] | None = None,
        workspace=None,
        cwd=None,
        use_context_v2: bool = True,
    ) -> DagExecutionResult:
        dag_run_id = new_id("dagrun")
        selected_skills = selected_skills or []
        self._emit(
            "planning.dag.started",
            dag_run_id,
            {
                "plan_id": plan.plan_id,
                "task_id": plan.task_id,
                "step_count": len(plan.steps),
                "max_parallel_read_only": self.max_parallel_read_only,
            },
        )

        dependencies = self._effective_dependencies(plan)
        current_plan = plan.with_status(PlanStatus.RUNNING)
        completed_keys: set[str] = set()
        failed_keys: set[str] = set()
        skipped_keys: set[str] = set()
        running_results: list[AgentRunResult] = []
        completed_step_ids: list[str] = []
        failed_step_ids: list[str] = []
        skipped_step_ids: list[str] = []

        while True:
            pending = [
                step
                for step in current_plan.steps
                if step.status == PlanStepStatus.PENDING
                and step.step_key not in skipped_keys
                and all(dependency in completed_keys for dependency in dependencies[step.step_key])
            ]
            if not pending:
                break

            write_frontier = [step for step in pending if self._is_write_step(step)]
            if write_frontier:
                frontier = [min(write_frontier, key=lambda step: step.index)]
            else:
                frontier = pending[: self.max_parallel_read_only]

            self._emit(
                "planning.dag.frontier_selected",
                dag_run_id,
                {
                    "plan_id": plan.plan_id,
                    "step_ids": [step.step_id for step in frontier],
                    "step_keys": [step.step_key for step in frontier],
                    "parallel": len(frontier) > 1,
                },
            )

            for step in frontier:
                current_plan = current_plan.with_step_status(step.step_id, PlanStepStatus.RUNNING)
                self._emit_node(
                    "planning.dag.node.started",
                    dag_run_id,
                    plan,
                    step,
                    {"execution_mode": self._execution_mode(step)},
                )

            results = self._run_frontier(
                task,
                current_plan=current_plan,
                frontier=frontier,
                selected_skills=selected_skills,
                workspace=workspace,
                cwd=cwd,
                use_context_v2=use_context_v2,
            )
            running_results.extend(results[step.step_id] for step in frontier)

            failed_this_round: list[PlanStep] = []
            for step in frontier:
                result = results[step.step_id]
                if result.status == "ok":
                    completed_keys.add(step.step_key)
                    completed_step_ids.append(step.step_id)
                    current_plan = current_plan.with_step_status(
                        step.step_id,
                        PlanStepStatus.COMPLETED,
                    )
                    self._emit_node("planning.dag.node.completed", dag_run_id, plan, step, {})
                else:
                    failed_keys.add(step.step_key)
                    failed_step_ids.append(step.step_id)
                    failed_this_round.append(step)
                    current_plan = current_plan.with_step_status(
                        step.step_id,
                        PlanStepStatus.FAILED,
                    )
                    self._emit_node(
                        "planning.dag.node.failed",
                        dag_run_id,
                        plan,
                        step,
                        {
                            "error_code": result.metadata.get("error_code")
                            or "planning.dag.node_failed"
                        },
                    )

            if failed_this_round:
                for step in current_plan.steps:
                    if step.status != PlanStepStatus.PENDING:
                        continue
                    skipped_keys.add(step.step_key)
                    skipped_step_ids.append(step.step_id)
                    current_plan = current_plan.with_step_status(
                        step.step_id,
                        PlanStepStatus.SKIPPED,
                    )
                    self._emit_node("planning.dag.node.skipped", dag_run_id, plan, step, {})
                failed_plan = current_plan.with_status(PlanStatus.FAILED)
                final_message = self._final_message(running_results)
                self._emit(
                    "planning.dag.failed",
                    dag_run_id,
                    {
                        "plan_id": plan.plan_id,
                        "failed_step_ids": failed_step_ids,
                        "skipped_step_ids": skipped_step_ids,
                    },
                )
                return DagExecutionResult(
                    plan=failed_plan,
                    agent_run_results=running_results,
                    completed_step_ids=completed_step_ids,
                    failed_step_ids=failed_step_ids,
                    skipped_step_ids=skipped_step_ids,
                    final_message=final_message,
                    status="error",
                    metadata={
                        "dag_run_id": dag_run_id,
                        "error_code": "planning.dag.node_failed",
                    },
                )

        completed_plan = current_plan.with_status(PlanStatus.COMPLETED)
        final_message = self._final_message(running_results)
        self._emit(
            "planning.dag.completed",
            dag_run_id,
            {
                "plan_id": plan.plan_id,
                "completed_step_ids": completed_step_ids,
            },
        )
        return DagExecutionResult(
            plan=completed_plan,
            agent_run_results=running_results,
            completed_step_ids=completed_step_ids,
            failed_step_ids=failed_step_ids,
            skipped_step_ids=skipped_step_ids,
            final_message=final_message,
            status="ok",
            metadata={"dag_run_id": dag_run_id},
        )

    def _run_frontier(
        self,
        task: str | AgentTask,
        *,
        current_plan: TaskPlan,
        frontier: list[PlanStep],
        selected_skills: list[Skill],
        workspace,
        cwd,
        use_context_v2: bool,
    ) -> dict[str, AgentRunResult]:
        if len(frontier) == 1:
            step = frontier[0]
            return {
                step.step_id: self._run_step(
                    task,
                    step=step,
                    current_plan=current_plan,
                    selected_skills=selected_skills,
                    workspace=workspace,
                    cwd=cwd,
                    use_context_v2=use_context_v2,
                )
            }
        results: dict[str, AgentRunResult] = {}
        max_workers = min(len(frontier), self.max_parallel_read_only)
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(
                    self._run_step,
                    task,
                    step=step,
                    current_plan=current_plan,
                    selected_skills=selected_skills,
                    workspace=workspace,
                    cwd=cwd,
                    use_context_v2=use_context_v2,
                ): step
                for step in frontier
            }
            for future in as_completed(futures):
                step = futures[future]
                results[step.step_id] = future.result()
        return results

    def _run_step(
        self,
        task: str | AgentTask,
        *,
        step: PlanStep,
        current_plan: TaskPlan,
        selected_skills: list[Skill],
        workspace,
        cwd,
        use_context_v2: bool,
    ) -> AgentRunResult:
        single_step_plan = replace(current_plan, steps=[step])
        return self.agent_runtime.run(
            self._step_task(task, step),
            workspace=workspace,
            cwd=cwd,
            plan=single_step_plan,
            selected_skills=selected_skills,
            use_context_v2=use_context_v2,
            execution_mode=self._execution_mode(step),
        )

    def _step_task(self, task: str | AgentTask, step: PlanStep) -> AgentTask:
        from xcode_agent.agent.actions import AgentTask

        base_text = task.text if isinstance(task, AgentTask) else str(task)
        workspace = task.workspace if isinstance(task, AgentTask) else None
        return AgentTask.create(
            (
                f"{base_text}\n\n"
                f"Current DAG step {step.index} ({step.step_key}): "
                f"[{step.kind}] {step.description}\n"
                f"Depends on: {', '.join(step.depends_on) or '(none)'}\n"
                f"Suggested tools: {', '.join(step.suggested_tools)}\n"
                f"Required context: {', '.join(step.required_context)}\n"
                f"Success criteria: {', '.join(step.success_criteria)}"
            ),
            workspace=workspace,
            metadata={"parent_task_id": task.task_id if isinstance(task, AgentTask) else None},
        )

    def _effective_dependencies(self, plan: TaskPlan) -> dict[str, list[str]]:
        if any(step.depends_on or step.metadata.get("depends_on_declared") for step in plan.steps):
            return {step.step_key: list(step.depends_on) for step in plan.steps}
        dependencies: dict[str, list[str]] = {}
        previous_key = None
        for step in plan.steps:
            dependencies[step.step_key] = [previous_key] if previous_key else []
            previous_key = step.step_key
        return dependencies

    def _execution_mode(self, step: PlanStep) -> str:
        return "write" if self._is_write_step(step) else "read_only"

    def _is_write_step(self, step: PlanStep) -> bool:
        if step.kind == "edit":
            return True
        return any(tool in WRITE_COMMANDS for tool in step.suggested_tools)

    def _final_message(self, results: list[AgentRunResult]) -> str:
        messages = [
            result.final_message.strip()
            for result in results
            if result.final_message and result.final_message.strip()
        ]
        return "\n\n".join(messages) if messages else "DAG plan completed."

    def _emit_node(
        self,
        event_type: str,
        dag_run_id: str,
        plan: TaskPlan,
        step: PlanStep,
        payload: dict[str, Any],
    ) -> None:
        self._emit(
            event_type,
            dag_run_id,
            {
                "plan_id": plan.plan_id,
                "task_id": plan.task_id,
                "step_id": step.step_id,
                "step_key": step.step_key,
                **payload,
            },
        )

    def _emit(self, event_type: str, turn_id: str, payload: dict[str, Any]) -> None:
        event_bus = getattr(self.agent_runtime, "event_bus", None)
        if event_bus is None:
            return
        event_bus.emit(event_type, turn_id=turn_id, source="planning.dag_executor", payload=payload)
