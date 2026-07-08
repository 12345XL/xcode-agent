from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from xcode_agent.agent.actions import AgentAction, AgentRun, AgentTask, utc_now
from xcode_agent.agent.checkpoint import AgentCheckpoint, CheckpointStore
from xcode_agent.agent.errors import AgentActionParseError
from xcode_agent.agent.history import MessageHistory
from xcode_agent.agent.observations import AgentObservation
from xcode_agent.agent.parser import AgentActionParser
from xcode_agent.agent.result import AgentRunResult, AgentStep
from xcode_agent.agent.run_policy import RunPolicy, build_run_policy
from xcode_agent.agent.state import AgentStatus
from xcode_agent.commands import default_command_registry
from xcode_agent.context.assembler import ContextAssembler
from xcode_agent.context.assembler_v2 import ContextAssemblerV2
from xcode_agent.context.budget import ContextBudget
from xcode_agent.context.tokens import (
    estimate_json_tokens,
    estimate_message_tokens,
    estimate_text_tokens,
    truncate_text_to_tokens,
)
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events.event_bus import EventBus
from xcode_agent.llm.client import LLMClient
from xcode_agent.llm.errors import LLMError
from xcode_agent.llm.messages import LLMMessage, LLMRequest, LLMToolCall
from xcode_agent.locks import LockError, LockStore
from xcode_agent.locks.workspace_lock import WORKSPACE_WRITE_LOCK
from xcode_agent.planning.models import TaskPlan
from xcode_agent.planning.planner import LLMPlanner, Planner, PlanRequest
from xcode_agent.recovery import RunStateStore
from xcode_agent.workspace.workspace import Workspace

if TYPE_CHECKING:
    from xcode_agent.skills.model import Skill
    from xcode_agent.skills.registry import SkillRegistry


ExecutionMode = Literal["write", "read_only"]
WRITE_COMMANDS = frozenset({"patch.create", "patch.apply", "patch.rollback", "init"})


@dataclass(frozen=True)
class AgentRunOptions:
    max_steps: int = 8
    plan: TaskPlan | None = None
    selected_skills: list[Skill] = field(default_factory=list)
    use_context_v2: bool = False


class AgentRuntime:
    def __init__(
        self,
        *,
        llm_client: LLMClient,
        session_runtime: SessionRuntime | None = None,
        context_assembler: ContextAssembler | None = None,
        context_assembler_v2: ContextAssemblerV2 | None = None,
        action_parser: AgentActionParser | None = None,
        checkpoint_store: CheckpointStore | None = None,
        max_steps: int = 8,
        model: str | None = None,
        model_profile: str | None = None,
        context_budget: ContextBudget | None = None,
        history_max_tokens: int | None = None,
        max_output_tokens: int | None = None,
    ) -> None:
        self.llm_client = llm_client
        self.session_runtime = session_runtime or SessionRuntime(default_command_registry())
        self.context_assembler = context_assembler or ContextAssembler()
        self.context_assembler_v2 = context_assembler_v2 or ContextAssemblerV2()
        self.action_parser = action_parser or AgentActionParser()
        self.checkpoint_store = checkpoint_store
        self.max_steps = max_steps
        self.model = model
        self.model_profile = model_profile
        self.context_budget = context_budget or ContextBudget()
        self.history_max_tokens = history_max_tokens
        self.max_output_tokens = max_output_tokens

    @property
    def event_bus(self) -> EventBus:
        return self.session_runtime.event_bus

    def run(
        self,
        task: str | AgentTask,
        *,
        workspace: str | Path | None = None,
        cwd: str | Path | None = None,
        plan: TaskPlan | None = None,
        selected_skills: list[Skill] | None = None,
        use_context_v2: bool = False,
        execution_mode: ExecutionMode = "write",
    ) -> AgentRunResult:
        agent_task = self._normalize_task(task, workspace)
        workspace_root = self._workspace_root(agent_task, workspace)
        cwd_path = Path(cwd).resolve() if cwd is not None else workspace_root
        selected_skills = selected_skills or []
        run_policy = build_run_policy(
            agent_task.text,
            default_max_steps=self.max_steps,
            has_plan=plan is not None,
            has_selected_skills=bool(selected_skills),
            use_context_v2=use_context_v2,
        )
        Workspace.load(workspace_root).layout.ensure()
        checkpoint_store = self.checkpoint_store or CheckpointStore(workspace_root)
        run = AgentRun.start(
            agent_task.task_id,
            metadata={
                "workspace": str(workspace_root),
                "max_steps": run_policy.max_steps,
                "run_policy": run_policy.to_dict(),
                "execution_mode": execution_mode,
            },
        )
        run_state_store = RunStateStore(workspace_root)
        run_state_store.start_run(
            run,
            agent_task,
            model_profile=self.model_profile or self.model,
            metadata={
                "max_steps": run_policy.max_steps,
                "run_policy": run_policy.to_dict(),
                "execution_mode": execution_mode,
            },
        )
        if execution_mode == "write":
            try:
                LockStore(workspace_root).acquire(
                    WORKSPACE_WRITE_LOCK,
                    owner_run_id=run.run_id,
                    metadata={"agent_run_id": run.run_id},
                )
            except LockError as exc:
                return self._failed_result(
                    run=run,
                    task=agent_task,
                    steps=[],
                    error_code=exc.error_code,
                    message=str(exc),
                    workspace=workspace_root,
                    run_policy=run_policy,
                    termination_reason="error",
                    last_tool_status="none",
                    execution_mode=execution_mode,
                )
        history = MessageHistory(
            run.run_id,
            max_messages=400,
            max_message_chars=None,
            max_tokens=self.history_max_tokens,
        )
        steps: list[AgentStep] = []
        open_patch_ids: list[str] = []
        latest_checkpoint_path: Path | None = None
        context_bundle_id: str | None = None
        context_budget_report: dict[str, Any] | None = None
        llm_usage_report: dict[str, Any] | None = None
        file_changes_made = False
        tool_calls_used = 0

        self._emit(
            "agent.run.started",
            run.run_id,
            {
                "task_id": agent_task.task_id,
                "plan_id": plan.plan_id if plan else None,
                "selected_skill_ids": [skill.skill_id for skill in selected_skills],
                "run_policy": run_policy.to_dict(),
                "execution_mode": execution_mode,
            },
        )
        if plan is not None:
            self._emit(
                "planning.plan.generated",
                run.run_id,
                {
                    "plan_id": plan.plan_id,
                    "state": plan.status.value,
                    "step_count": len(plan.steps),
                },
            )
        if selected_skills:
            self._emit(
                "skill.matched",
                run.run_id,
                {
                    "skill_ids": [skill.skill_id for skill in selected_skills],
                    "skill_names": [skill.name for skill in selected_skills],
                },
            )

        try:
            if use_context_v2 or plan is not None or selected_skills:
                self._emit(
                    "context.v2.requested",
                    run.run_id,
                    {"plan_id": plan.plan_id if plan else None},
                )
                bundle_v2 = self.context_assembler_v2.assemble(
                    root=workspace_root,
                    task=agent_task,
                    plan=plan,
                    selected_skills=selected_skills,
                    available_commands=self._command_names(),
                )
                context_bundle_id = bundle_v2.bundle_id
                context_budget_report = bundle_v2.budget_report.to_dict()
                history.add_system(bundle_v2.content, phase="Phase D", warnings=bundle_v2.warnings)
                self._emit(
                    "context.v2.selected",
                    run.run_id,
                    {
                        "context_bundle_id": bundle_v2.bundle_id,
                        "selected_item_ids": [item.item_id for item in bundle_v2.items],
                        "used_chars": bundle_v2.budget_report.used_chars,
                    },
                )
                self._emit(
                    "context.v2.compressed",
                    run.run_id,
                    {
                        "context_bundle_id": bundle_v2.bundle_id,
                        "task_id": agent_task.task_id,
                        "plan_id": plan.plan_id if plan else None,
                        "selected_skill_ids": [skill.skill_id for skill in selected_skills],
                        "budget_report": bundle_v2.budget_report.to_dict(),
                    },
                )
                self._emit(
                    "context.v2.budget_applied",
                    run.run_id,
                    bundle_v2.budget_report.to_dict(),
                )
                warnings = bundle_v2.warnings
                context_chars = len(bundle_v2.content)
            else:
                bundle = self.context_assembler.assemble_for_agent(
                    root=workspace_root,
                    task=agent_task.text,
                    commands=self._command_summaries(),
                )
                history.add_system(bundle.content, phase="Phase C", warnings=bundle.warnings)
                warnings = bundle.warnings
                context_chars = len(bundle.content)
            history.add_user(agent_task.text, task_id=agent_task.task_id)
            self._emit(
                "agent.context.assembled",
                run.run_id,
                {
                    "warnings": warnings,
                    "context_chars": context_chars,
                    "context_bundle_id": context_bundle_id,
                },
            )
            if run_policy.direct_answer:
                return self._run_direct_answer(
                    run=run,
                    task=agent_task,
                    checkpoint_store=checkpoint_store,
                    history=history,
                    workspace_root=workspace_root,
                    open_patch_ids=open_patch_ids,
                    plan=plan,
                    selected_skills=selected_skills,
                    context_bundle_id=context_bundle_id,
                    context_budget_report=context_budget_report,
                    run_policy=run_policy,
                )
        except Exception as exc:
            return self._failed_result(
                run=run,
                task=agent_task,
                steps=steps,
                error_code="agent.context_failed",
                message=str(exc),
                workspace=workspace_root,
                plan=plan,
                selected_skills=selected_skills,
                context_bundle_id=context_bundle_id,
                context_budget_report=context_budget_report,
                run_policy=run_policy,
                termination_reason="error",
                last_tool_status="none",
            )

        pending_actions: list[AgentAction] = []
        for step_index in range(1, run_policy.max_steps + 1):
            current_plan_step = self._current_plan_step(plan, step_index)
            if current_plan_step is not None:
                self._emit(
                    "planning.step.started",
                    run.run_id,
                    {
                        "plan_id": plan.plan_id if plan else None,
                        "plan_step_id": current_plan_step.step_id,
                        "step_index": current_plan_step.index,
                    },
                )
            self._emit(
                "agent.step.started",
                run.run_id,
                {
                    "step_index": step_index,
                    "task_id": agent_task.task_id,
                    "plan_step_id": current_plan_step.step_id if current_plan_step else None,
                },
            )
            if pending_actions:
                action = pending_actions.pop(0)
            else:
                request_messages = history.to_llm_messages()
                tools = self._llm_tool_definitions_for_policy(
                    run_policy,
                    file_changes_made=file_changes_made,
                    tool_calls_used=tool_calls_used,
                    execution_mode=execution_mode,
                )
                request_messages, trim_report = self._fit_messages_to_prompt_budget(
                    request_messages,
                    tools=tools,
                )
                prompt_estimate = self._estimate_llm_prompt(request_messages, tools=tools)
                request = LLMRequest.create(
                    request_messages,
                    model=self.model,
                    max_output_tokens=self.max_output_tokens,
                    tools=tools,
                    metadata={
                        "run_id": run.run_id,
                        "step_index": step_index,
                        "plan_id": plan.plan_id if plan else None,
                        "current_plan_step_id": (
                            current_plan_step.step_id if current_plan_step else None
                        ),
                        "prompt_estimate": prompt_estimate,
                        "prompt_trim_report": trim_report,
                        "execution_mode": execution_mode,
                    },
                )
                self._emit(
                    "agent.llm.requested",
                    run.run_id,
                    {
                        "request_id": request.request_id,
                        "prompt_estimate": prompt_estimate,
                        "prompt_trim_report": trim_report,
                    },
                )
                try:
                    response = self.llm_client.complete(request)
                except LLMError as exc:
                    error_code = getattr(exc, "error_code", "llm.request_failed")
                    self._emit(
                        "agent.llm.failed",
                        run.run_id,
                        {"request_id": request.request_id, "error_code": error_code},
                    )
                    return self._failed_result(
                        run=run,
                        task=agent_task,
                        steps=steps,
                        error_code=error_code,
                        message=str(exc),
                        checkpoint_path=latest_checkpoint_path,
                        workspace=workspace_root,
                        open_patch_ids=open_patch_ids,
                        plan=plan,
                        selected_skills=selected_skills,
                        context_bundle_id=context_bundle_id,
                        context_budget_report=context_budget_report,
                        run_policy=run_policy,
                        termination_reason="error",
                        last_tool_status=(
                            steps[-1].observation.status
                            if steps and steps[-1].observation is not None
                            else "none"
                        ),
                    )
                self._emit(
                    "agent.llm.responded",
                    run.run_id,
                    {
                        "response_id": response.response_id,
                        "content_chars": len(response.content),
                        "tool_call_count": len(response.tool_calls),
                        "usage": response.usage,
                    },
                )
                llm_usage_report = self._llm_usage_report(
                    request=request,
                    response=response,
                    prompt_estimate=prompt_estimate,
                )
                if llm_usage_report is not None:
                    self._emit("agent.llm.usage_calibrated", run.run_id, llm_usage_report)

                try:
                    actions = self._actions_from_response(response)
                except AgentActionParseError as exc:
                    history.add_assistant(
                        response.content,
                        **self._assistant_response_metadata(response),
                    )
                    observation = AgentObservation.error(
                        "parse",
                        error_code=exc.error_code,
                        summary=str(exc),
                    )
                    step = self._make_step(
                        run_id=run.run_id,
                        index=step_index,
                        state_before=AgentStatus.PARSING_ACTION,
                        action=None,
                        observation=observation,
                        state_after=AgentStatus.FAILED,
                    )
                    steps.append(step)
                    latest_checkpoint_path = self._save_checkpoint(
                        checkpoint_store=checkpoint_store,
                        run=run,
                        task=agent_task,
                        step_index=step_index,
                        status=AgentStatus.FAILED,
                        history=history,
                        action=None,
                        observation=observation,
                        open_patch_ids=open_patch_ids,
                        plan=plan,
                        current_plan_step_id=(
                            current_plan_step.step_id if current_plan_step else None
                        ),
                        selected_skills=selected_skills,
                        context_bundle_id=context_bundle_id,
                        context_budget_report=context_budget_report,
                    )
                    self._emit(
                        "agent.action.parse_failed",
                        run.run_id,
                        {"error_code": exc.error_code, "error": str(exc)},
                    )
                    if current_plan_step is not None:
                        self._emit(
                            "planning.step.failed",
                            run.run_id,
                            {
                                "plan_id": plan.plan_id if plan else None,
                                "plan_step_id": current_plan_step.step_id,
                                "state": "failed",
                                "error_code": exc.error_code,
                            },
                        )
                    return self._failed_result(
                        run=run,
                        task=agent_task,
                        steps=steps,
                        error_code=exc.error_code,
                        message=str(exc),
                        checkpoint_path=latest_checkpoint_path,
                        workspace=workspace_root,
                        open_patch_ids=open_patch_ids,
                        plan=plan,
                        selected_skills=selected_skills,
                        context_bundle_id=context_bundle_id,
                        context_budget_report=context_budget_report,
                        run_policy=run_policy,
                        termination_reason="error",
                        last_tool_status=(
                            steps[-1].observation.status
                            if steps and steps[-1].observation is not None
                            else "none"
                        ),
                    )

                remaining_steps = run_policy.max_steps - step_index + 1
                actions = actions[:remaining_steps]
                action = actions[0]
                pending_actions.extend(actions[1:])
                history.add_assistant(
                    response.content,
                    **self._assistant_response_metadata(response),
                    tool_calls=self._assistant_tool_calls_for_actions(actions),
                )
            self._emit(
                "agent.action.parsed",
                run.run_id,
                {"action_id": action.action_id, "type": action.type},
            )

            if action.type == "finish":
                final_message = action.final_message()
                history.add_assistant(final_message, final=True)
                step = self._make_step(
                    run_id=run.run_id,
                    index=step_index,
                    state_before=AgentStatus.PARSING_ACTION,
                    action=action,
                    observation=None,
                    state_after=AgentStatus.COMPLETED,
                )
                steps.append(step)
                latest_checkpoint_path = self._save_checkpoint(
                    checkpoint_store=checkpoint_store,
                    run=run,
                    task=agent_task,
                    step_index=step_index,
                    status=AgentStatus.COMPLETED,
                    history=history,
                    action=action,
                    observation=None,
                    open_patch_ids=open_patch_ids,
                    plan=plan,
                    current_plan_step_id=(
                        current_plan_step.step_id if current_plan_step else None
                    ),
                    selected_skills=selected_skills,
                    context_bundle_id=context_bundle_id,
                    context_budget_report=context_budget_report,
                )
                self._emit(
                    "agent.step.completed",
                    run.run_id,
                    {"step_index": step_index, "status": AgentStatus.COMPLETED.value},
                )
                if current_plan_step is not None:
                    self._emit(
                        "planning.step.completed",
                        run.run_id,
                        {
                            "plan_id": plan.plan_id if plan else None,
                            "plan_step_id": current_plan_step.step_id,
                            "state": "completed",
                        },
                    )
                self._emit("agent.run.completed", run.run_id, {"step_count": len(steps)})
                self._finish_run_state(
                    workspace_root=workspace_root,
                    run_id=run.run_id,
                    status="completed",
                    step_count=len(steps),
                    checkpoint_path=latest_checkpoint_path,
                    open_patch_ids=open_patch_ids,
                )
                return AgentRunResult(
                    run_id=run.run_id,
                    task_id=agent_task.task_id,
                    status="ok",
                    final_message=final_message,
                    steps=steps,
                    metadata=self._metadata(
                        workspace_root,
                        len(steps),
                        latest_checkpoint_path,
                        plan=plan,
                        current_plan_step_id=(
                            current_plan_step.step_id if current_plan_step else None
                        ),
                        selected_skills=selected_skills,
                        context_bundle_id=context_bundle_id,
                        context_budget_report=context_budget_report,
                        llm_usage_report=llm_usage_report,
                        run_policy=run_policy,
                        termination_reason="finished",
                        last_tool_status=(
                            steps[-1].observation.status
                            if steps and steps[-1].observation is not None
                            else "none"
                        ),
                        execution_mode=execution_mode,
                    ),
                )

            if action.type == "ask_user":
                return self._failed_result(
                    run=run,
                    task=agent_task,
                    steps=steps,
                    error_code="agent.ask_user_unhandled",
                    message=action.args.get("message", "Agent requested user input."),
                    checkpoint_path=latest_checkpoint_path,
                    workspace=workspace_root,
                    open_patch_ids=open_patch_ids,
                    plan=plan,
                    selected_skills=selected_skills,
                    context_bundle_id=context_bundle_id,
                    context_budget_report=context_budget_report,
                    run_policy=run_policy,
                    termination_reason="ask_user",
                    last_tool_status=(
                        steps[-1].observation.status
                        if steps and steps[-1].observation is not None
                        else "none"
                    ),
                )

            if action.metadata.get("invalid_tool_call"):
                result = self._invalid_tool_call_result(action)
                self._emit(
                    "agent.tool.observed",
                    run.run_id,
                    {
                        "action_id": action.action_id,
                        "command": action.command_name,
                        "ok": False,
                        "error_code": result.metadata.get("error_code"),
                    },
                )
            else:
                if self._is_tool_allowed_by_policy(
                    action.command_name,
                    run_policy=run_policy,
                    file_changes_made=file_changes_made,
                    tool_calls_used=tool_calls_used,
                    execution_mode=execution_mode,
                ):
                    result = self._execute_tool_action(
                        action=action,
                        workspace_root=workspace_root,
                        cwd=cwd_path,
                        run_id=run.run_id,
                        step_index=step_index,
                        open_patch_ids=open_patch_ids,
                    )
                else:
                    result = self._policy_denied_tool_result(
                        action=action,
                        run_policy=run_policy,
                        file_changes_made=file_changes_made,
                        tool_calls_used=tool_calls_used,
                        execution_mode=execution_mode,
                    )
                    self._emit(
                        "agent.tool.requested",
                        run.run_id,
                        {"action_id": action.action_id, "command": action.command_name},
                    )
                    self._emit(
                        "agent.tool.observed",
                        run.run_id,
                        {
                            "action_id": action.action_id,
                            "command": action.command_name,
                            "ok": False,
                            "error_code": result.metadata.get("error_code"),
                        },
                    )
                tool_calls_used += 1
            observation = AgentObservation.from_tool_result(action.action_id, result)
            history.add_tool(
                observation.summary,
                action_id=action.action_id,
                tool_call_id=action.metadata.get("tool_call_id"),
                command_name=action.command_name,
            )
            self._track_patch_ids(action, result.content, open_patch_ids)
            if action.command_name == "patch.apply" and result.ok:
                file_changes_made = True
            step = self._make_step(
                run_id=run.run_id,
                index=step_index,
                state_before=AgentStatus.REQUESTING_TOOL,
                action=action,
                observation=observation,
                state_after=AgentStatus.CHECKPOINTING,
                metadata={
                    "plan_id": plan.plan_id if plan else None,
                    "current_plan_step_id": (
                        current_plan_step.step_id if current_plan_step else None
                    ),
                },
            )
            steps.append(step)
            latest_checkpoint_path = self._save_checkpoint(
                checkpoint_store=checkpoint_store,
                run=run,
                task=agent_task,
                step_index=step_index,
                status=AgentStatus.CHECKPOINTING,
                history=history,
                action=action,
                observation=observation,
                open_patch_ids=open_patch_ids,
                plan=plan,
                current_plan_step_id=(
                    current_plan_step.step_id if current_plan_step else None
                ),
                selected_skills=selected_skills,
                context_bundle_id=context_bundle_id,
                context_budget_report=context_budget_report,
            )
            self._emit(
                "agent.step.completed",
                run.run_id,
                {
                    "step_index": step_index,
                    "status": AgentStatus.CHECKPOINTING.value,
                    "tool_ok": result.ok,
                },
            )
            if current_plan_step is not None:
                if result.ok:
                    self._emit(
                        "planning.step.completed",
                        run.run_id,
                        {
                            "plan_id": plan.plan_id if plan else None,
                            "plan_step_id": current_plan_step.step_id,
                            "state": "completed",
                        },
                    )
                else:
                    self._emit(
                        "planning.step.failed",
                        run.run_id,
                        {
                            "plan_id": plan.plan_id if plan else None,
                            "plan_step_id": current_plan_step.step_id,
                            "state": "failed",
                            "error_code": result.metadata.get("error_code"),
                        },
                    )

        finalization_error: str | None = None
        history.add_user(
            (
                "The agent reached its step budget. Do not call tools. "
                "Based only on the previous observations, finish now with a concise "
                "final summary for the user."
            ),
            finalization=True,
        )
        final_messages = history.to_llm_messages()
        final_messages, final_trim_report = self._fit_messages_to_prompt_budget(
            final_messages,
            tools=[],
        )
        final_prompt_estimate = self._estimate_llm_prompt(final_messages, tools=[])
        final_request = LLMRequest.create(
            final_messages,
            model=self.model,
            max_output_tokens=self.max_output_tokens,
            tools=[],
            metadata={
                "run_id": run.run_id,
                "step_index": len(steps) + 1,
                "finalization": True,
                "max_steps": run_policy.max_steps,
                "prompt_estimate": final_prompt_estimate,
                "prompt_trim_report": final_trim_report,
            },
        )
        self._emit(
            "agent.llm.requested",
            run.run_id,
            {
                "request_id": final_request.request_id,
                "prompt_estimate": final_prompt_estimate,
                "prompt_trim_report": final_trim_report,
                "finalization": True,
            },
        )
        try:
            final_response = self.llm_client.complete(final_request)
        except LLMError as exc:
            finalization_error = str(exc)
            self._emit(
                "agent.finalization.failed",
                run.run_id,
                {
                    "request_id": final_request.request_id,
                    "error_code": getattr(exc, "error_code", "llm.request_failed"),
                },
            )
        else:
            self._emit(
                "agent.llm.responded",
                run.run_id,
                {
                    "response_id": final_response.response_id,
                    "content_chars": len(final_response.content),
                    "tool_call_count": len(final_response.tool_calls),
                    "usage": final_response.usage,
                    "finalization": True,
                },
            )
            llm_usage_report = self._llm_usage_report(
                request=final_request,
                response=final_response,
                prompt_estimate=final_prompt_estimate,
            )
            if llm_usage_report is not None:
                self._emit("agent.llm.usage_calibrated", run.run_id, llm_usage_report)
            history.add_assistant(
                final_response.content,
                **self._assistant_response_metadata(final_response),
            )
            try:
                final_action = self._final_action_from_response(final_response)
            except AgentActionParseError as exc:
                finalization_error = str(exc)
                self._emit(
                    "agent.finalization.failed",
                    run.run_id,
                    {"request_id": final_request.request_id, "error_code": exc.error_code},
                )
            else:
                final_message = final_action.final_message()
                history.add_assistant(final_message, final=True)
                last_observation = steps[-1].observation if steps else None
                finalized_status = (
                    "error"
                    if last_observation is not None and last_observation.status != "ok"
                    else "ok"
                )
                finalized_error_code = (
                    last_observation.error_code if finalized_status == "error" else None
                )
                finalized_error_message = (
                    last_observation.summary if finalized_status == "error" else None
                )
                final_step_index = len(steps) + 1
                final_plan_step = self._current_plan_step(plan, len(steps))
                final_step = self._make_step(
                    run_id=run.run_id,
                    index=final_step_index,
                    state_before=AgentStatus.PARSING_ACTION,
                    action=final_action,
                    observation=None,
                    state_after=AgentStatus.COMPLETED,
                    metadata={
                        "finalization": True,
                        "max_steps": run_policy.max_steps,
                        "plan_id": plan.plan_id if plan else None,
                        "current_plan_step_id": (
                            final_plan_step.step_id if final_plan_step else None
                        ),
                    },
                )
                steps.append(final_step)
                latest_checkpoint_path = self._save_checkpoint(
                    checkpoint_store=checkpoint_store,
                    run=run,
                    task=agent_task,
                    step_index=final_step_index,
                    status=AgentStatus.COMPLETED,
                    history=history,
                    action=final_action,
                    observation=None,
                    open_patch_ids=open_patch_ids,
                    plan=plan,
                    current_plan_step_id=(
                        final_plan_step.step_id if final_plan_step else None
                    ),
                    selected_skills=selected_skills,
                    context_bundle_id=context_bundle_id,
                    context_budget_report=context_budget_report,
                )
                if finalized_status == "ok":
                    self._emit(
                        "agent.run.completed",
                        run.run_id,
                        {"step_count": len(steps), "finalized_after_max_steps": True},
                    )
                else:
                    self._emit(
                        "agent.run.failed",
                        run.run_id,
                        {
                            "error_code": finalized_error_code
                            or "agent.max_steps_exceeded",
                            "finalized_after_max_steps": True,
                        },
                    )
                self._finish_run_state(
                    workspace_root=workspace_root,
                    run_id=run.run_id,
                    status="completed" if finalized_status == "ok" else "failed",
                    step_count=len(steps),
                    checkpoint_path=latest_checkpoint_path,
                    open_patch_ids=open_patch_ids,
                    error_code=finalized_error_code,
                    message=finalized_error_message,
                )
                metadata = {
                    **self._metadata(
                        workspace_root,
                        len(steps),
                        latest_checkpoint_path,
                        plan=plan,
                        current_plan_step_id=(
                            final_plan_step.step_id if final_plan_step else None
                        ),
                        selected_skills=selected_skills,
                        context_bundle_id=context_bundle_id,
                        context_budget_report=context_budget_report,
                        llm_usage_report=llm_usage_report,
                        run_policy=run_policy,
                        termination_reason="max_steps",
                        last_tool_status=(
                            last_observation.status
                            if last_observation is not None
                            else "none"
                        ),
                    ),
                    "finalized_after_max_steps": True,
                    "termination_reason": "max_steps",
                }
                if finalized_error_code is not None:
                    metadata["error_code"] = finalized_error_code
                return AgentRunResult(
                    run_id=run.run_id,
                    task_id=agent_task.task_id,
                    status=finalized_status,
                    final_message=final_message,
                    steps=steps,
                    metadata=metadata,
                )

        latest_checkpoint_path = self._save_checkpoint(
            checkpoint_store=checkpoint_store,
            run=run,
            task=agent_task,
            step_index=len(steps),
            status=AgentStatus.MAX_STEPS_EXCEEDED,
            history=history,
            action=steps[-1].action if steps else None,
            observation=steps[-1].observation if steps else None,
            open_patch_ids=open_patch_ids,
            plan=plan,
            current_plan_step_id=(
                self._current_plan_step(plan, len(steps)).step_id
                if self._current_plan_step(plan, len(steps)) is not None
                else None
            ),
            selected_skills=selected_skills,
            context_bundle_id=context_bundle_id,
            context_budget_report=context_budget_report,
        )
        self._emit(
            "agent.max_steps_exceeded",
            run.run_id,
            {"max_steps": run_policy.max_steps, "step_count": len(steps)},
        )
        if finalization_error is not None:
            self._emit(
                "agent.finalization.failed",
                run.run_id,
                {"error": finalization_error},
            )
        self._emit(
            "agent.run.failed",
            run.run_id,
            {"error_code": "agent.max_steps_exceeded"},
        )
        return self._failed_result(
            run=run,
            task=agent_task,
            steps=steps,
            error_code="agent.max_steps_exceeded",
            message="Agent reached max_steps before finishing.",
            checkpoint_path=latest_checkpoint_path,
            workspace=workspace_root,
            open_patch_ids=open_patch_ids,
            plan=plan,
            selected_skills=selected_skills,
            context_bundle_id=context_bundle_id,
            context_budget_report=context_budget_report,
            run_policy=run_policy,
            termination_reason="max_steps",
            last_tool_status=(
                steps[-1].observation.status
                if steps and steps[-1].observation is not None
                else "none"
            ),
        )

    def run_planned(
        self,
        task: str | AgentTask,
        *,
        workspace: str | Path | None = None,
        cwd: str | Path | None = None,
        planner: Planner | None = None,
        skill_registry: SkillRegistry | None = None,
    ) -> AgentRunResult:
        from xcode_agent.skills import default_skill_registry

        agent_task = self._normalize_task(task, workspace)
        registry = skill_registry or default_skill_registry(
            event_bus=self.event_bus,
            turn_id=agent_task.task_id,
        )
        selected_skills = registry.match(agent_task.text)
        self._emit(
            "planning.plan.requested",
            agent_task.task_id,
            {
                "task_id": agent_task.task_id,
                "status": "requested",
            },
        )
        plan_request = PlanRequest.create(
            task=agent_task,
            available_commands=self._command_names(),
            selected_skills=selected_skills,
        )
        active_planner = planner or LLMPlanner(self.llm_client, model=self.model)
        plan_response = active_planner.create_plan(plan_request)
        if plan_response.status == "error" or plan_response.plan is None:
            self._emit(
                "planning.plan.failed",
                agent_task.task_id,
                {
                    "task_id": agent_task.task_id,
                    "status": "failed",
                    "error_code": plan_response.error_code or "planning.plan_failed",
                },
            )
            run = AgentRun.start(agent_task.task_id)
            return self._failed_result(
                run=run,
                task=agent_task,
                steps=[],
                error_code=plan_response.error_code or "planning.plan_failed",
                message=plan_response.metadata.get("message", "Planner failed."),
                workspace=self._workspace_root(agent_task, workspace),
                selected_skills=selected_skills,
            )
        self._emit(
            "planning.plan.generated",
            agent_task.task_id,
            {
                "task_id": agent_task.task_id,
                "plan_id": plan_response.plan.plan_id,
                "status": plan_response.plan.status.value,
            },
        )
        self._emit(
            "planning.plan.parsed",
            agent_task.task_id,
            {
                "task_id": agent_task.task_id,
                "plan_id": plan_response.plan.plan_id,
                "status": plan_response.plan.status.value,
            },
        )
        selected_skills = (
            registry.match(agent_task.text, plan=plan_response.plan) or selected_skills
        )
        return self.run(
            agent_task,
            workspace=workspace,
            cwd=cwd,
            plan=plan_response.plan,
            selected_skills=selected_skills,
            use_context_v2=True,
        )

    def run_planned_dag(
        self,
        task: str | AgentTask,
        *,
        workspace: str | Path | None = None,
        cwd: str | Path | None = None,
        planner: Planner | None = None,
        skill_registry: SkillRegistry | None = None,
        max_parallel_read_only: int = 2,
    ) -> AgentRunResult:
        from xcode_agent.planning.dag_executor import DagPlanExecutor
        from xcode_agent.skills import default_skill_registry

        agent_task = self._normalize_task(task, workspace)
        registry = skill_registry or default_skill_registry(
            event_bus=self.event_bus,
            turn_id=agent_task.task_id,
        )
        selected_skills = registry.match(agent_task.text)
        self._emit(
            "planning.plan.requested",
            agent_task.task_id,
            {
                "task_id": agent_task.task_id,
                "status": "requested",
                "execution": "dag",
            },
        )
        plan_request = PlanRequest.create(
            task=agent_task,
            available_commands=self._command_names(),
            selected_skills=selected_skills,
            metadata={"execution": "dag"},
        )
        active_planner = planner or LLMPlanner(self.llm_client, model=self.model)
        plan_response = active_planner.create_plan(plan_request)
        if plan_response.status == "error" or plan_response.plan is None:
            self._emit(
                "planning.plan.failed",
                agent_task.task_id,
                {
                    "task_id": agent_task.task_id,
                    "status": "failed",
                    "error_code": plan_response.error_code or "planning.plan_failed",
                    "execution": "dag",
                },
            )
            run = AgentRun.start(agent_task.task_id)
            return self._failed_result(
                run=run,
                task=agent_task,
                steps=[],
                error_code=plan_response.error_code or "planning.plan_failed",
                message=plan_response.metadata.get("message", "Planner failed."),
                workspace=self._workspace_root(agent_task, workspace),
                selected_skills=selected_skills,
            )
        self._emit(
            "planning.plan.generated",
            agent_task.task_id,
            {
                "task_id": agent_task.task_id,
                "plan_id": plan_response.plan.plan_id,
                "status": plan_response.plan.status.value,
                "execution": "dag",
            },
        )
        self._emit(
            "planning.plan.parsed",
            agent_task.task_id,
            {
                "task_id": agent_task.task_id,
                "plan_id": plan_response.plan.plan_id,
                "status": plan_response.plan.status.value,
                "execution": "dag",
            },
        )
        selected_skills = (
            registry.match(agent_task.text, plan=plan_response.plan) or selected_skills
        )
        dag_result = DagPlanExecutor(
            self,
            max_parallel_read_only=max_parallel_read_only,
        ).execute(
            agent_task,
            workspace=workspace,
            cwd=cwd,
            plan=plan_response.plan,
            selected_skills=selected_skills,
            use_context_v2=True,
        )
        return dag_result.to_agent_result(task_id=agent_task.task_id)

    def _execute_tool_action(
        self,
        *,
        action: AgentAction,
        workspace_root: Path,
        cwd: Path,
        run_id: str,
        step_index: int,
        open_patch_ids: list[str],
    ):
        assert action.command_name is not None
        user_input = self._prepare_action_args(action, workspace_root, open_patch_ids)
        self._emit(
            "agent.tool.requested",
            run_id,
            {"action_id": action.action_id, "command": action.command_name},
        )
        result = self.session_runtime.run(
            action.command_name,
            user_input,
            workspace=workspace_root,
            cwd=cwd,
            session_id=run_id,
            metadata={
                "agent_run_id": run_id,
                "agent_action_id": action.action_id,
                "agent_step_index": step_index,
                "agent_commands": self._allowed_command_summaries(),
            },
        )
        self._emit(
            "agent.tool.observed",
            run_id,
            {
                "action_id": action.action_id,
                "command": action.command_name,
                "ok": result.ok,
                "error_code": result.metadata.get("error_code"),
            },
        )
        return result

    def _run_direct_answer(
        self,
        *,
        run: AgentRun,
        task: AgentTask,
        checkpoint_store: CheckpointStore,
        history: MessageHistory,
        workspace_root: Path,
        open_patch_ids: list[str],
        plan: TaskPlan | None,
        selected_skills: list[Skill],
        context_bundle_id: str | None,
        context_budget_report: dict[str, Any] | None,
        run_policy: RunPolicy,
    ) -> AgentRunResult:
        step_index = 1
        self._emit(
            "agent.step.started",
            run.run_id,
            {
                "step_index": step_index,
                "task_id": task.task_id,
                "direct_answer": True,
            },
        )
        request_messages = history.to_llm_messages()
        request_messages, trim_report = self._fit_messages_to_prompt_budget(
            request_messages,
            tools=[],
        )
        prompt_estimate = self._estimate_llm_prompt(request_messages, tools=[])
        request = LLMRequest.create(
            request_messages,
            model=self.model,
            max_output_tokens=self.max_output_tokens,
            tools=[],
            metadata={
                "run_id": run.run_id,
                "step_index": step_index,
                "direct_answer": True,
                "run_policy": run_policy.to_dict(),
                "prompt_estimate": prompt_estimate,
                "prompt_trim_report": trim_report,
            },
        )
        self._emit(
            "agent.llm.requested",
            run.run_id,
            {
                "request_id": request.request_id,
                "prompt_estimate": prompt_estimate,
                "prompt_trim_report": trim_report,
                "direct_answer": True,
            },
        )
        try:
            response = self.llm_client.complete(request)
        except LLMError as exc:
            error_code = getattr(exc, "error_code", "llm.request_failed")
            self._emit(
                "agent.llm.failed",
                run.run_id,
                {"request_id": request.request_id, "error_code": error_code},
            )
            return self._failed_result(
                run=run,
                task=task,
                steps=[],
                error_code=error_code,
                message=str(exc),
                workspace=workspace_root,
                open_patch_ids=open_patch_ids,
                plan=plan,
                selected_skills=selected_skills,
                context_bundle_id=context_bundle_id,
                context_budget_report=context_budget_report,
                run_policy=run_policy,
                termination_reason="error",
                last_tool_status="none",
            )

        self._emit(
            "agent.llm.responded",
            run.run_id,
            {
                "response_id": response.response_id,
                "content_chars": len(response.content),
                "tool_call_count": len(response.tool_calls),
                "usage": response.usage,
                "direct_answer": True,
            },
        )
        llm_usage_report = self._llm_usage_report(
            request=request,
            response=response,
            prompt_estimate=prompt_estimate,
        )
        if llm_usage_report is not None:
            self._emit("agent.llm.usage_calibrated", run.run_id, llm_usage_report)
        history.add_assistant(
            response.content,
            **self._assistant_response_metadata(response),
        )

        try:
            action = self._final_action_from_response(response)
        except AgentActionParseError as exc:
            observation = AgentObservation.error(
                "parse",
                error_code=exc.error_code,
                summary=str(exc),
            )
            step = self._make_step(
                run_id=run.run_id,
                index=step_index,
                state_before=AgentStatus.PARSING_ACTION,
                action=None,
                observation=observation,
                state_after=AgentStatus.FAILED,
                metadata={"direct_answer": True, "run_policy": run_policy.to_dict()},
            )
            checkpoint_path = self._save_checkpoint(
                checkpoint_store=checkpoint_store,
                run=run,
                task=task,
                step_index=step_index,
                status=AgentStatus.FAILED,
                history=history,
                action=None,
                observation=observation,
                open_patch_ids=open_patch_ids,
                plan=plan,
                selected_skills=selected_skills,
                context_bundle_id=context_bundle_id,
                context_budget_report=context_budget_report,
            )
            self._emit(
                "agent.action.parse_failed",
                run.run_id,
                {"error_code": exc.error_code, "error": str(exc), "direct_answer": True},
            )
            return self._failed_result(
                run=run,
                task=task,
                steps=[step],
                error_code=exc.error_code,
                message=str(exc),
                checkpoint_path=checkpoint_path,
                workspace=workspace_root,
                open_patch_ids=open_patch_ids,
                plan=plan,
                selected_skills=selected_skills,
                context_bundle_id=context_bundle_id,
                context_budget_report=context_budget_report,
                run_policy=run_policy,
                termination_reason="error",
                last_tool_status="none",
            )

        final_message = action.final_message()
        history.add_assistant(final_message, final=True)
        step = self._make_step(
            run_id=run.run_id,
            index=step_index,
            state_before=AgentStatus.PARSING_ACTION,
            action=action,
            observation=None,
            state_after=AgentStatus.COMPLETED,
            metadata={"direct_answer": True, "run_policy": run_policy.to_dict()},
        )
        checkpoint_path = self._save_checkpoint(
            checkpoint_store=checkpoint_store,
            run=run,
            task=task,
            step_index=step_index,
            status=AgentStatus.COMPLETED,
            history=history,
            action=action,
            observation=None,
            open_patch_ids=open_patch_ids,
            plan=plan,
            selected_skills=selected_skills,
            context_bundle_id=context_bundle_id,
            context_budget_report=context_budget_report,
        )
        self._emit(
            "agent.step.completed",
            run.run_id,
            {
                "step_index": step_index,
                "status": AgentStatus.COMPLETED.value,
                "direct_answer": True,
            },
        )
        self._emit(
            "agent.run.completed",
            run.run_id,
            {"step_count": 1, "direct_answer": True},
        )
        self._finish_run_state(
            workspace_root=workspace_root,
            run_id=run.run_id,
            status="completed",
            step_count=1,
            checkpoint_path=checkpoint_path,
            open_patch_ids=open_patch_ids,
        )
        return AgentRunResult(
            run_id=run.run_id,
            task_id=task.task_id,
            status="ok",
            final_message=final_message,
            steps=[step],
            metadata=self._metadata(
                workspace_root,
                1,
                checkpoint_path,
                plan=plan,
                selected_skills=selected_skills,
                context_bundle_id=context_bundle_id,
                context_budget_report=context_budget_report,
                llm_usage_report=llm_usage_report,
                run_policy=run_policy,
                termination_reason="finished",
                last_tool_status="none",
            ),
        )

    def _action_from_response(self, response) -> AgentAction:
        return self._actions_from_response(response)[0]

    def _actions_from_response(self, response) -> list[AgentAction]:
        if response.tool_calls:
            return [self._action_from_tool_call(tool_call) for tool_call in response.tool_calls]
        try:
            return [self.action_parser.parse(response.content)]
        except AgentActionParseError:
            if response.metadata.get("native_tool_calls") and response.content.strip():
                return [
                    AgentAction.finish(
                        response.content.strip(),
                        rationale=(
                            "OpenAI-compatible response returned natural language "
                            "with no tool calls."
                        ),
                        metadata={"response_id": response.response_id, "native_finish": True},
                    )
                ]
            raise

    def _final_action_from_response(self, response) -> AgentAction:
        if response.tool_calls:
            raise AgentActionParseError("finalization response must not call tools")
        try:
            action = self.action_parser.parse(response.content)
        except AgentActionParseError:
            if response.content.strip():
                return AgentAction.finish(
                    response.content.strip(),
                    rationale="Finalization response returned natural language.",
                    metadata={"response_id": response.response_id, "finalization": True},
                )
            raise
        if action.type != "finish":
            raise AgentActionParseError("finalization response must finish")
        return action

    def _action_from_tool_call(self, tool_call: LLMToolCall) -> AgentAction:
        command_name = self._command_name_for_tool_call(tool_call.name)
        argument_parse_error = tool_call.metadata.get("argument_parse_error")
        if argument_parse_error:
            return AgentAction.call_tool(
                command_name,
                tool_call.arguments,
                rationale="Model returned invalid OpenAI-compatible tool arguments.",
                metadata={
                    "tool_call_id": tool_call.tool_call_id,
                    "tool_name": tool_call.name,
                    "raw_arguments": tool_call.raw_arguments,
                    "native_tool_call": True,
                    "invalid_tool_call": True,
                    "error_code": "agent.invalid_tool_arguments",
                    "error_message": str(argument_parse_error),
                },
            )
        if command_name not in self.action_parser.allowed_commands:
            return AgentAction.call_tool(
                command_name,
                tool_call.arguments,
                rationale="Model returned an unsupported OpenAI-compatible tool_call.",
                metadata={
                    "tool_call_id": tool_call.tool_call_id,
                    "tool_name": tool_call.name,
                    "raw_arguments": tool_call.raw_arguments,
                    "native_tool_call": True,
                    "invalid_tool_call": True,
                    "error_code": "agent.tool_not_allowed",
                },
            )
        return AgentAction.call_tool(
            command_name,
            tool_call.arguments,
            rationale="Model returned an OpenAI-compatible tool_call.",
            metadata={
                "tool_call_id": tool_call.tool_call_id,
                "tool_name": tool_call.name,
                "raw_arguments": tool_call.raw_arguments,
                "native_tool_call": True,
            },
        )

    def _assistant_tool_calls_for_action(self, action: AgentAction) -> list[dict[str, Any]]:
        if not action.metadata.get("native_tool_call"):
            return []
        tool_call_id = action.metadata.get("tool_call_id")
        tool_name = action.metadata.get("tool_name")
        raw_arguments = action.metadata.get("raw_arguments")
        if not all(isinstance(value, str) and value for value in (tool_call_id, tool_name)):
            return []
        if not isinstance(raw_arguments, str):
            raw_arguments = "{}"
        return [
            {
                "id": tool_call_id,
                "type": "function",
                "function": {
                    "name": tool_name,
                    "arguments": raw_arguments,
                },
            }
        ]

    def _assistant_tool_calls_for_actions(
        self, actions: list[AgentAction]
    ) -> list[dict[str, Any]]:
        return [
            tool_call
            for action in actions
            for tool_call in self._assistant_tool_calls_for_action(action)
        ]

    def _assistant_response_metadata(self, response) -> dict[str, Any]:
        metadata: dict[str, Any] = {"response_id": response.response_id}
        for key in ("reasoning_content", "reasoning"):
            value = response.metadata.get(key)
            if isinstance(value, str) and value:
                metadata[key] = value
        return metadata

    def _estimate_llm_prompt(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[dict[str, Any]],
    ) -> dict[str, Any]:
        message_tokens = estimate_message_tokens(messages)
        tool_schema_tokens = estimate_json_tokens(tools) if tools else 0
        estimated_prompt_tokens = message_tokens + tool_schema_tokens
        role_tokens = {
            "system": estimate_message_tokens(
                message for message in messages if message.role == "system"
            ),
            "user": estimate_message_tokens(
                message for message in messages if message.role == "user"
            ),
            "assistant": estimate_message_tokens(
                message for message in messages if message.role == "assistant"
            ),
            "tool": estimate_message_tokens(
                message for message in messages if message.role == "tool"
            ),
        }
        prompt_budget_remaining = (
            self.history_max_tokens - estimated_prompt_tokens
            if self.history_max_tokens is not None
            else None
        )
        return {
            "estimated_prompt_tokens": estimated_prompt_tokens,
            "message_tokens": message_tokens,
            "tool_schema_tokens": tool_schema_tokens,
            "role_tokens": role_tokens,
            "message_count": len(messages),
            "tool_schema_count": len(tools),
            "safe_input_tokens": self.history_max_tokens,
            "prompt_budget_remaining_tokens": prompt_budget_remaining,
            "max_output_tokens": self.max_output_tokens,
            "model": self.model,
        }

    def _fit_messages_to_prompt_budget(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[dict[str, Any]],
    ) -> tuple[list[LLMMessage], dict[str, Any]]:
        if self.history_max_tokens is None:
            return messages, {"trimmed": False}
        tool_schema_tokens = estimate_json_tokens(tools) if tools else 0
        message_budget = max(128, self.history_max_tokens - tool_schema_tokens)
        current = estimate_message_tokens(messages)
        if current <= message_budget:
            return messages, {
                "trimmed": False,
                "message_budget_tokens": message_budget,
                "tool_schema_tokens": tool_schema_tokens,
                "message_tokens": current,
            }

        fitted = list(messages)
        trimmed_messages = 0
        for index in range(len(fitted) - 1, -1, -1):
            message = fitted[index]
            if message.role == "system":
                continue
            current = estimate_message_tokens(fitted)
            overflow = current - message_budget
            if overflow <= 0:
                break
            content_tokens = estimate_text_tokens(message.content)
            if content_tokens <= 32:
                continue
            target = max(32, content_tokens - overflow - 64)
            fitted[index] = LLMMessage(
                role=message.role,
                content=truncate_text_to_tokens(message.content, target),
                metadata={**message.metadata, "prompt_budget_trimmed": True},
            )
            trimmed_messages += 1

        if estimate_message_tokens(fitted) > message_budget:
            for index, message in enumerate(fitted):
                if message.role != "system":
                    continue
                current = estimate_message_tokens(fitted)
                overflow = current - message_budget
                if overflow <= 0:
                    break
                content_tokens = estimate_text_tokens(message.content)
                target = max(64, content_tokens - overflow - 64)
                fitted[index] = LLMMessage(
                    role=message.role,
                    content=truncate_text_to_tokens(message.content, target),
                    metadata={**message.metadata, "prompt_budget_trimmed": True},
                )
                trimmed_messages += 1

        final_tokens = estimate_message_tokens(fitted)
        return fitted, {
            "trimmed": True,
            "trimmed_messages": trimmed_messages,
            "message_budget_tokens": message_budget,
            "tool_schema_tokens": tool_schema_tokens,
            "message_tokens_before": current,
            "message_tokens_after": final_tokens,
            "over_budget_tokens": max(0, final_tokens - message_budget),
        }

    def _llm_usage_report(
        self,
        *,
        request: LLMRequest,
        response,
        prompt_estimate: dict[str, Any],
    ) -> dict[str, Any] | None:
        prompt_tokens = self._usage_int(response.usage, "prompt_tokens")
        completion_tokens = self._usage_int(response.usage, "completion_tokens")
        total_tokens = self._usage_int(response.usage, "total_tokens")
        if prompt_tokens <= 0 and completion_tokens <= 0 and total_tokens <= 0:
            return None
        estimated = int(prompt_estimate.get("estimated_prompt_tokens") or 0)
        delta = prompt_tokens - estimated if prompt_tokens > 0 else None
        ratio = round(prompt_tokens / estimated, 4) if prompt_tokens > 0 and estimated > 0 else None
        return {
            "request_id": request.request_id,
            "response_id": response.response_id,
            "model": response.model or request.model or self.model,
            "model_profile": self.model_profile,
            "estimated_prompt_tokens": estimated,
            "actual_prompt_tokens": prompt_tokens or None,
            "prompt_token_delta": delta,
            "estimate_ratio": ratio,
            "completion_tokens": completion_tokens or None,
            "total_tokens": total_tokens or None,
            "safe_input_tokens": self.history_max_tokens,
            "max_output_tokens": self.max_output_tokens,
            "prompt_estimate": prompt_estimate,
            "usage": response.usage,
            "finalization": bool(request.metadata.get("finalization")),
        }

    def _usage_int(self, usage: dict[str, Any], key: str) -> int:
        try:
            return int(usage.get(key, 0) or 0)
        except (TypeError, ValueError):
            return 0

    def _invalid_tool_call_result(self, action: AgentAction) -> ToolResult:
        command_name = action.command_name or "<unknown>"
        error_code = str(action.metadata.get("error_code") or "agent.tool_not_allowed")
        if error_code == "agent.invalid_tool_arguments":
            parse_error = str(
                action.metadata.get("error_message")
                or "tool_call arguments must be a valid JSON object"
            )
            return ToolResult(
                name=command_name,
                ok=False,
                content={
                    "error": "Tool arguments must be a valid JSON object.",
                    "reason": error_code,
                    "details": parse_error,
                    "retryable": True,
                },
                metadata={
                    "error_code": error_code,
                    "reason": error_code,
                    "retryable": True,
                },
            )
        allowed_commands = sorted(self.action_parser.allowed_commands)
        return ToolResult(
            name=command_name,
            ok=False,
            content={
                "error": f"Command is not allowed for agent use: {command_name}",
                "reason": "agent.tool_not_allowed",
                "allowed_commands": allowed_commands,
            },
            metadata={
                "error_code": "agent.tool_not_allowed",
                "reason": "agent.tool_not_allowed",
            },
        )

    def _policy_denied_tool_result(
        self,
        *,
        action: AgentAction,
        run_policy: RunPolicy,
        file_changes_made: bool = False,
        tool_calls_used: int = 0,
        execution_mode: ExecutionMode = "write",
    ) -> ToolResult:
        command_name = action.command_name or "<unknown>"
        if execution_mode == "read_only" and command_name in WRITE_COMMANDS:
            reason = f"{command_name} is not allowed during a read-only DAG sub-run."
        else:
            reason = run_policy.denial_reason(
                command_name,
                file_changes_made=file_changes_made,
                tool_calls_used=tool_calls_used,
            )
        return ToolResult(
            name=command_name,
            ok=False,
            content={
                "error": reason,
                "reason": "agent.tool_policy_denied",
                "command": command_name,
                "retryable": True,
                "run_policy": run_policy.to_dict(),
                "execution_mode": execution_mode,
            },
            metadata={
                "error_code": "agent.tool_policy_denied",
                "reason": "agent.tool_policy_denied",
                "retryable": True,
            },
        )

    def _prepare_action_args(
        self,
        action: AgentAction,
        workspace_root: Path,
        open_patch_ids: list[str],
    ) -> dict[str, Any]:
        args = self._resolve_placeholders(dict(action.args), open_patch_ids)
        if action.command_name == "workspace.info":
            args.setdefault("root", str(workspace_root))
        return args

    def _resolve_placeholders(self, value: Any, open_patch_ids: list[str]) -> Any:
        if value == "$last_patch_id" and open_patch_ids:
            return open_patch_ids[-1]
        if isinstance(value, dict):
            return {
                key: self._resolve_placeholders(child, open_patch_ids)
                for key, child in value.items()
            }
        if isinstance(value, list):
            return [self._resolve_placeholders(child, open_patch_ids) for child in value]
        return value

    def _save_checkpoint(
        self,
        *,
        checkpoint_store: CheckpointStore,
        run: AgentRun,
        task: AgentTask,
        step_index: int,
        status: AgentStatus,
        history: MessageHistory,
        action: AgentAction | None,
        observation: AgentObservation | None,
        open_patch_ids: list[str],
        plan: TaskPlan | None = None,
        current_plan_step_id: str | None = None,
        selected_skills: list[Skill] | None = None,
        context_bundle_id: str | None = None,
        context_budget_report: dict[str, Any] | None = None,
    ) -> Path:
        checkpoint = AgentCheckpoint.create(
            run_id=run.run_id,
            task_id=task.task_id,
            step_index=step_index,
            status=status,
            message_history_summary=history.summarize(),
            last_action=action,
            last_observation=observation,
            open_patch_ids=list(open_patch_ids),
            metadata={
                "workspace": str(task.workspace) if task.workspace else None,
                **self._phase_d_metadata(
                    plan=plan,
                    current_plan_step_id=current_plan_step_id,
                    selected_skills=selected_skills or [],
                    context_bundle_id=context_bundle_id,
                    context_budget_report=context_budget_report,
                ),
            },
        )
        path = checkpoint_store.save(checkpoint)
        self._emit(
            "agent.checkpoint.saved",
            run.run_id,
            {"checkpoint_id": checkpoint.checkpoint_id, "path": str(path)},
        )
        return path

    def _make_step(
        self,
        *,
        run_id: str,
        index: int,
        state_before: AgentStatus,
        action: AgentAction | None,
        observation: AgentObservation | None,
        state_after: AgentStatus,
        metadata: dict[str, Any] | None = None,
    ) -> AgentStep:
        return AgentStep.create(
            run_id=run_id,
            index=index,
            state_before=state_before,
            action=action,
            observation=observation,
            state_after=state_after,
            created_at=utc_now(),
            metadata=metadata,
        )

    def _track_patch_ids(
        self,
        action: AgentAction,
        content: Any,
        open_patch_ids: list[str],
    ) -> None:
        if not isinstance(content, dict):
            return
        patch_id = content.get("patch_id")
        if not isinstance(patch_id, str):
            return
        if action.command_name == "patch.create" and patch_id not in open_patch_ids:
            open_patch_ids.append(patch_id)
        if action.command_name in {"patch.apply", "patch.rollback"} and patch_id in open_patch_ids:
            open_patch_ids.remove(patch_id)

    def _command_summaries(self) -> list[dict[str, Any]]:
        return [
            {
                "name": command.name,
                "description": command.description,
                "requires_workspace": command.requires_workspace,
            }
            for command in self.session_runtime.registry.list()
        ]

    def _allowed_command_summaries(self) -> list[dict[str, Any]]:
        allowed = self.action_parser.allowed_commands
        return [
            {
                "name": command.name,
                "description": command.description,
                "requires_workspace": command.requires_workspace,
            }
            for command in self.session_runtime.registry.list()
            if command.name in allowed
        ]

    def _command_names(self) -> list[str]:
        return [command.name for command in self.session_runtime.registry.list()]

    def _llm_tool_definitions(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        allowed = self.action_parser.allowed_commands
        for command in self.session_runtime.registry.list():
            if command.name not in allowed:
                continue
            if not command.input_schema:
                continue
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": self._tool_name_for_command(command.name),
                        "description": f"{command.name}: {command.description}",
                        "parameters": command.input_schema,
                    },
                }
            )
        return tools

    def _llm_tool_definitions_for_policy(
        self,
        run_policy: RunPolicy,
        *,
        file_changes_made: bool = False,
        tool_calls_used: int = 0,
        execution_mode: ExecutionMode = "write",
    ) -> list[dict[str, Any]]:
        if not run_policy.allow_tools:
            return []
        tools: list[dict[str, Any]] = []
        for tool in self._llm_tool_definitions():
            function = tool.get("function")
            if not isinstance(function, dict):
                continue
            tool_name = function.get("name")
            if not isinstance(tool_name, str):
                continue
            command_name = self._command_name_for_tool_call(tool_name)
            if execution_mode == "read_only" and command_name in WRITE_COMMANDS:
                continue
            if run_policy.allows_tool(
                command_name,
                file_changes_made=file_changes_made,
                tool_calls_used=tool_calls_used,
            ):
                tools.append(tool)
        return tools

    def _is_tool_allowed_by_policy(
        self,
        command_name: str | None,
        *,
        run_policy: RunPolicy,
        file_changes_made: bool = False,
        tool_calls_used: int = 0,
        execution_mode: ExecutionMode = "write",
    ) -> bool:
        if command_name is None:
            return False
        if execution_mode == "read_only" and command_name in WRITE_COMMANDS:
            return False
        return run_policy.allows_tool(
            command_name,
            file_changes_made=file_changes_made,
            tool_calls_used=tool_calls_used,
        )

    def _tool_name_for_command(self, command_name: str) -> str:
        return command_name.replace(".", "__")

    def _command_name_for_tool_call(self, tool_name: str) -> str:
        return tool_name.replace("__", ".")

    def _normalize_task(self, task: str | AgentTask, workspace: str | Path | None) -> AgentTask:
        if isinstance(task, AgentTask):
            return task
        return AgentTask.create(task, workspace=workspace)

    def _workspace_root(self, task: AgentTask, workspace: str | Path | None) -> Path:
        if workspace is not None:
            return Path(workspace).resolve()
        if task.workspace is not None:
            return task.workspace.resolve()
        return Path.cwd().resolve()

    def _failed_result(
        self,
        *,
        run: AgentRun,
        task: AgentTask,
        steps: list[AgentStep],
        error_code: str,
        message: str,
        checkpoint_path: Path | None = None,
        workspace: Path | None = None,
        open_patch_ids: list[str] | None = None,
        plan: TaskPlan | None = None,
        selected_skills: list[Skill] | None = None,
        context_bundle_id: str | None = None,
        context_budget_report: dict[str, Any] | None = None,
        run_policy: RunPolicy | None = None,
        termination_reason: str | None = None,
        last_tool_status: str | None = None,
        execution_mode: ExecutionMode = "write",
    ) -> AgentRunResult:
        self._emit("agent.run.failed", run.run_id, {"error_code": error_code})
        self._finish_run_state(
            workspace_root=workspace or task.workspace,
            run_id=run.run_id,
            status="failed",
            step_count=len(steps),
            checkpoint_path=checkpoint_path,
            open_patch_ids=open_patch_ids or [],
            error_code=error_code,
            message=message,
        )
        return AgentRunResult(
            run_id=run.run_id,
            task_id=task.task_id,
            status="error",
            final_message=message,
            steps=steps,
            metadata={
                **self._metadata(
                    workspace,
                    len(steps),
                    checkpoint_path,
                    plan=plan,
                    selected_skills=selected_skills or [],
                    context_bundle_id=context_bundle_id,
                    context_budget_report=context_budget_report,
                    run_policy=run_policy,
                    termination_reason=termination_reason,
                    last_tool_status=last_tool_status,
                    execution_mode=execution_mode,
                ),
                "error_code": error_code,
            },
        )

    def _metadata(
        self,
        workspace: Path | None,
        step_count: int,
        checkpoint_path: Path | None,
        *,
        plan: TaskPlan | None = None,
        current_plan_step_id: str | None = None,
        selected_skills: list[Skill] | None = None,
        context_bundle_id: str | None = None,
        context_budget_report: dict[str, Any] | None = None,
        llm_usage_report: dict[str, Any] | None = None,
        run_policy: RunPolicy | None = None,
        termination_reason: str | None = None,
        last_tool_status: str | None = None,
        execution_mode: ExecutionMode = "write",
    ) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "step_count": step_count,
            "workspace": str(workspace) if workspace is not None else None,
            "execution_mode": execution_mode,
            **self._phase_d_metadata(
                plan=plan,
                current_plan_step_id=current_plan_step_id,
                selected_skills=selected_skills or [],
                context_bundle_id=context_bundle_id,
                context_budget_report=context_budget_report,
            ),
            "llm_usage_report": llm_usage_report,
        }
        if checkpoint_path is not None:
            metadata["checkpoint_path"] = str(checkpoint_path)
        if run_policy is not None:
            metadata["run_policy"] = run_policy.to_dict()
        if termination_reason is not None:
            metadata["termination_reason"] = termination_reason
        if last_tool_status is not None:
            metadata["last_tool_status"] = last_tool_status
        return metadata

    def _phase_d_metadata(
        self,
        *,
        plan: TaskPlan | None = None,
        current_plan_step_id: str | None = None,
        selected_skills: list[Skill] | None = None,
        context_bundle_id: str | None = None,
        context_budget_report: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        selected_skills = selected_skills or []
        return {
            "plan_id": plan.plan_id if plan else None,
            "current_plan_step_id": current_plan_step_id,
            "selected_skill_ids": [skill.skill_id for skill in selected_skills],
            "context_bundle_id": context_bundle_id,
            "context_budget_report": context_budget_report,
        }

    def _current_plan_step(self, plan: TaskPlan | None, step_index: int):
        if plan is None or not plan.steps:
            return None
        index = max(0, min(step_index - 1, len(plan.steps) - 1))
        return plan.steps[index]

    def _emit(self, event_type: str, run_id: str, payload: dict[str, Any]) -> None:
        self.event_bus.emit(
            event_type,
            turn_id=run_id,
            source="agent.runtime",
            payload=payload,
        )

    def _finish_run_state(
        self,
        *,
        workspace_root: Path | None,
        run_id: str,
        status: str,
        step_count: int,
        checkpoint_path: Path | None,
        open_patch_ids: list[str],
        error_code: str | None = None,
        message: str | None = None,
    ) -> None:
        if workspace_root is None:
            return
        try:
            RunStateStore(workspace_root).finish_run(
                run_id,
                status=status,
                step_count=step_count,
                latest_checkpoint_path=checkpoint_path,
                pending_patch_ids=list(open_patch_ids),
                error_code=error_code,
                message=message,
            )
            LockStore(workspace_root).release_for_owner(
                run_id,
                lock_type=WORKSPACE_WRITE_LOCK,
            )
        except Exception:
            return
