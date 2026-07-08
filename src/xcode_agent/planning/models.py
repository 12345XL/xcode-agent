from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from xcode_agent.agent.actions import utc_now
from xcode_agent.core.ids import new_id

PlanStepKind = Literal["inspect", "analyze", "edit", "verify", "summarize", "ask_user"]
ALLOWED_PLAN_STEP_KINDS: set[str] = {
    "inspect",
    "analyze",
    "edit",
    "verify",
    "summarize",
    "ask_user",
}


class PlanStatus(StrEnum):
    DRAFT = "draft"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INVALID = "invalid"


class PlanStepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class PlanStep:
    step_id: str
    plan_id: str
    index: int
    kind: PlanStepKind
    description: str
    step_key: str = ""
    depends_on: list[str] = field(default_factory=list)
    suggested_tools: list[str] = field(default_factory=list)
    required_context: list[str] = field(default_factory=list)
    success_criteria: list[str] = field(default_factory=list)
    status: PlanStepStatus = PlanStepStatus.PENDING
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        plan_id: str,
        index: int,
        kind: PlanStepKind,
        description: str,
        step_key: str | None = None,
        depends_on: list[str] | None = None,
        suggested_tools: list[str] | None = None,
        required_context: list[str] | None = None,
        success_criteria: list[str] | None = None,
        status: PlanStepStatus = PlanStepStatus.PENDING,
        metadata: dict[str, Any] | None = None,
    ) -> PlanStep:
        return cls(
            step_id=new_id("pst"),
            plan_id=plan_id,
            index=index,
            kind=kind,
            description=description,
            step_key=step_key or f"step_{index}",
            depends_on=depends_on or [],
            suggested_tools=suggested_tools or [],
            required_context=required_context or [],
            success_criteria=success_criteria or [],
            status=status,
            metadata=metadata or {},
        )

    def with_status(self, status: PlanStepStatus) -> PlanStep:
        return replace(self, status=status)

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "plan_id": self.plan_id,
            "index": self.index,
            "kind": self.kind,
            "description": self.description,
            "step_key": self.step_key,
            "depends_on": self.depends_on,
            "suggested_tools": self.suggested_tools,
            "required_context": self.required_context,
            "success_criteria": self.success_criteria,
            "status": self.status.value,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlanStep:
        return cls(
            step_id=str(data["step_id"]),
            plan_id=str(data["plan_id"]),
            index=int(data["index"]),
            kind=_coerce_kind(str(data["kind"])),
            description=str(data["description"]),
            step_key=str(data.get("step_key") or data.get("key") or f"step_{data['index']}"),
            depends_on=list(data.get("depends_on", [])),
            suggested_tools=list(data.get("suggested_tools", [])),
            required_context=list(data.get("required_context", [])),
            success_criteria=list(data.get("success_criteria", [])),
            status=PlanStepStatus(str(data.get("status", PlanStepStatus.PENDING.value))),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class TaskPlan:
    plan_id: str
    task_id: str
    goal: str
    steps: list[PlanStep]
    status: PlanStatus
    created_at: datetime
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        task_id: str,
        goal: str,
        steps: list[PlanStep] | None = None,
        status: PlanStatus = PlanStatus.DRAFT,
        metadata: dict[str, Any] | None = None,
    ) -> TaskPlan:
        plan_id = new_id("plan")
        return cls(
            plan_id=plan_id,
            task_id=task_id,
            goal=goal,
            steps=[
                replace(step, plan_id=plan_id, index=index)
                for index, step in enumerate(steps or [], start=1)
            ],
            status=status,
            created_at=utc_now(),
            metadata=metadata or {},
        )

    @classmethod
    def from_parts(
        cls,
        *,
        task_id: str,
        goal: str,
        step_specs: list[dict[str, Any]],
        status: PlanStatus = PlanStatus.READY,
        metadata: dict[str, Any] | None = None,
    ) -> TaskPlan:
        plan_id = new_id("plan")
        steps = [
            PlanStep.create(
                plan_id=plan_id,
                index=index,
                kind=_coerce_kind(str(spec["kind"])),
                description=str(spec["description"]),
                step_key=str(spec.get("step_key") or spec.get("key") or f"step_{index}"),
                depends_on=list(spec.get("depends_on", [])),
                suggested_tools=list(spec.get("suggested_tools", [])),
                required_context=list(spec.get("required_context", [])),
                success_criteria=list(spec.get("success_criteria", [])),
                metadata=dict(spec.get("metadata", {})),
            )
            for index, spec in enumerate(step_specs, start=1)
        ]
        return cls(
            plan_id=plan_id,
            task_id=task_id,
            goal=goal,
            steps=steps,
            status=status,
            created_at=utc_now(),
            metadata=metadata or {},
        )

    def with_status(self, status: PlanStatus) -> TaskPlan:
        return replace(self, status=status)

    def with_step_status(self, step_id: str, status: PlanStepStatus) -> TaskPlan:
        return replace(
            self,
            steps=[
                step.with_status(status) if step.step_id == step_id else step
                for step in self.steps
            ],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "task_id": self.task_id,
            "goal": self.goal,
            "steps": [step.to_dict() for step in self.steps],
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskPlan:
        return cls(
            plan_id=str(data["plan_id"]),
            task_id=str(data["task_id"]),
            goal=str(data["goal"]),
            steps=[PlanStep.from_dict(step) for step in data.get("steps", [])],
            status=PlanStatus(str(data["status"])),
            created_at=datetime.fromisoformat(str(data["created_at"])),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class PlanError:
    error_code: str
    message: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class PlanResult:
    ok: bool
    plan: TaskPlan | None = None
    error: PlanError | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def success(cls, plan: TaskPlan, *, metadata: dict[str, Any] | None = None) -> PlanResult:
        return cls(ok=True, plan=plan, metadata=metadata or {})

    @classmethod
    def failure(
        cls,
        error_code: str,
        message: str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> PlanResult:
        return cls(
            ok=False,
            error=PlanError(error_code=error_code, message=message, metadata=metadata or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "plan": self.plan.to_dict() if self.plan else None,
            "error": self.error.to_dict() if self.error else None,
            "metadata": self.metadata,
        }


def _coerce_kind(value: str) -> PlanStepKind:
    if value not in ALLOWED_PLAN_STEP_KINDS:
        raise ValueError(f"Unsupported plan step kind: {value}")
    return value  # type: ignore[return-value]
