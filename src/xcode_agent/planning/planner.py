from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Protocol

from xcode_agent.agent.actions import AgentTask
from xcode_agent.core.ids import new_id
from xcode_agent.llm.client import LLMClient
from xcode_agent.llm.errors import LLMError
from xcode_agent.llm.messages import LLMMessage, LLMRequest
from xcode_agent.planning.errors import PlanningError
from xcode_agent.planning.models import PlanStatus, TaskPlan
from xcode_agent.planning.parser import PlanParser

if TYPE_CHECKING:
    from xcode_agent.skills.model import Skill


@dataclass(frozen=True)
class PlanRequest:
    request_id: str
    task: AgentTask
    available_commands: list[str]
    selected_skills: list[Skill] = field(default_factory=list)
    context_summary: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        task: AgentTask,
        available_commands: list[str],
        selected_skills: list[Skill] | None = None,
        context_summary: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> PlanRequest:
        return cls(
            request_id=new_id("preq"),
            task=task,
            available_commands=available_commands,
            selected_skills=selected_skills or [],
            context_summary=context_summary,
            metadata=metadata or {},
        )


@dataclass(frozen=True)
class PlanResponse:
    response_id: str
    raw_content: str
    plan: TaskPlan | None
    status: Literal["ok", "error"]
    error_code: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def ok(
        cls,
        plan: TaskPlan,
        *,
        raw_content: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> PlanResponse:
        return cls(
            response_id=new_id("pres"),
            raw_content=raw_content,
            plan=plan,
            status="ok",
            metadata=metadata or {},
        )

    @classmethod
    def error(
        cls,
        error_code: str,
        message: str,
        *,
        raw_content: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> PlanResponse:
        return cls(
            response_id=new_id("pres"),
            raw_content=raw_content or message,
            plan=None,
            status="error",
            error_code=error_code,
            metadata={"message": message, **(metadata or {})},
        )


class Planner(Protocol):
    def create_plan(self, request: PlanRequest) -> PlanResponse:
        raise NotImplementedError


class LLMPlanner:
    def __init__(self, llm_client: LLMClient, *, model: str | None = None) -> None:
        self.llm_client = llm_client
        self.model = model

    def create_plan(self, request: PlanRequest) -> PlanResponse:
        prompt = self._prompt(request)
        try:
            response = self.llm_client.complete(
                LLMRequest.create(
                    [
                        LLMMessage(
                            role="system",
                            content=(
                                "Create a safe executable plan for a coding agent. "
                                "Return only one JSON object with keys goal, steps, and "
                                "optional metadata. Each step requires key, kind, description, "
                                "depends_on, suggested_tools, required_context, and "
                                "success_criteria. key must be stable and unique. depends_on "
                                "must list earlier step keys only; use [] for independent "
                                "steps that may run in parallel. "
                                "Never propose direct file writes or shell commands."
                            ),
                        ),
                        LLMMessage(role="user", content=prompt),
                    ],
                    model=self.model,
                    metadata={"plan_request_id": request.request_id},
                )
            )
            plan = PlanParser(request.available_commands).parse(
                self._json_content(response.content),
                task_id=request.task.task_id,
            )
        except (LLMError, PlanningError) as exc:
            return PlanResponse.error(
                getattr(exc, "error_code", "planning.plan_failed"),
                str(exc),
            )
        return PlanResponse.ok(
            plan.with_status(PlanStatus.READY),
            raw_content=response.content,
            metadata={"planner": "llm", "request_id": response.response_id},
        )

    def _prompt(self, request: PlanRequest) -> str:
        skills = [skill.name for skill in request.selected_skills]
        return (
            f"Task: {request.task.text}\n"
            f"Available commands: {request.available_commands}\n"
            f"Selected skills: {skills}\n"
            f"Context summary: {request.context_summary or '(none)'}"
        )

    def _json_content(self, content: str) -> str:
        text = content.strip()
        if text.startswith("```") and text.endswith("```"):
            lines = text.splitlines()
            if len(lines) >= 3:
                return "\n".join(lines[1:-1]).strip()
        return text


class FakePlanner:
    def __init__(
        self,
        plans: list[TaskPlan] | None = None,
        *,
        fail_when_empty: bool = False,
    ) -> None:
        self._plans = deque(plans or [])
        self.fail_when_empty = fail_when_empty
        self.requests: list[PlanRequest] = []

    def create_plan(self, request: PlanRequest) -> PlanResponse:
        self.requests.append(request)
        if self._plans:
            plan = self._plans.popleft()
            return PlanResponse.ok(plan.with_status(PlanStatus.READY))
        if self.fail_when_empty:
            return PlanResponse.error(
                "planning.fake_planner_empty",
                "FakePlanner has no queued plans.",
            )
        return PlanResponse.ok(self._fallback_plan(request))

    def _fallback_plan(self, request: PlanRequest) -> TaskPlan:
        suggested_tools = (
            ["workspace.info"] if "workspace.info" in request.available_commands else []
        )
        return TaskPlan.from_parts(
            task_id=request.task.task_id,
            goal=request.task.text,
            step_specs=[
                {
                    "kind": "inspect",
                    "description": "Inspect the workspace and gather initial context.",
                    "suggested_tools": suggested_tools,
                    "required_context": ["workspace rules", "available commands"],
                    "success_criteria": ["workspace context captured"],
                },
                {
                    "kind": "summarize",
                    "description": "Summarize the findings and next safe action.",
                    "suggested_tools": [],
                    "required_context": ["inspection result"],
                    "success_criteria": ["summary produced"],
                },
            ],
            metadata={"planner": "fake", "fallback": True},
        )
