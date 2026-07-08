from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from xcode_agent.agent.actions import AgentTask
from xcode_agent.agent.observations import AgentObservation
from xcode_agent.context.budget import ContextBudget
from xcode_agent.core.ids import new_id

if TYPE_CHECKING:
    from xcode_agent.planning.models import TaskPlan
    from xcode_agent.skills.model import Skill


@dataclass(frozen=True)
class ContextRequest:
    request_id: str
    task: AgentTask
    plan: TaskPlan | None
    selected_skills: list[Skill]
    recent_observations: list[AgentObservation]
    memory_items: list[Any]
    available_commands: list[str]
    budget: ContextBudget
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        task: AgentTask,
        plan: TaskPlan | None = None,
        selected_skills: list[Skill] | None = None,
        recent_observations: list[AgentObservation] | None = None,
        memory_items: list[Any] | None = None,
        available_commands: list[str] | None = None,
        budget: ContextBudget | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ContextRequest:
        return cls(
            request_id=new_id("ctxreq"),
            task=task,
            plan=plan,
            selected_skills=selected_skills or [],
            recent_observations=recent_observations or [],
            memory_items=memory_items or [],
            available_commands=available_commands or [],
            budget=budget or ContextBudget(),
            metadata=metadata or {},
        )


@dataclass(frozen=True)
class ContextItem:
    item_id: str
    source: str
    title: str
    content: str
    relevance_score: float = 0.0
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        source: str,
        title: str,
        content: str,
        relevance_score: float = 0.0,
        reason: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> ContextItem:
        return cls(
            item_id=new_id("ctx"),
            source=source,
            title=title,
            content=content,
            relevance_score=relevance_score,
            reason=reason,
            metadata=metadata or {},
        )

    def with_rank(self, *, relevance_score: float, reason: str) -> ContextItem:
        return ContextItem(
            item_id=self.item_id,
            source=self.source,
            title=self.title,
            content=self.content,
            relevance_score=relevance_score,
            reason=reason,
            metadata=self.metadata,
        )

    def with_content(self, content: str, *, truncated: bool = False) -> ContextItem:
        metadata = dict(self.metadata)
        if truncated:
            metadata["truncated"] = True
        return ContextItem(
            item_id=self.item_id,
            source=self.source,
            title=self.title,
            content=content,
            relevance_score=self.relevance_score,
            reason=self.reason,
            metadata=metadata,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "source": self.source,
            "title": self.title,
            "content": self.content,
            "relevance_score": self.relevance_score,
            "reason": self.reason,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class ContextBudgetReport:
    max_chars: int
    used_chars: int
    max_tokens: int | None = None
    used_tokens: int | None = None
    dropped_items: list[str] = field(default_factory=list)
    truncated_items: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_chars": self.max_chars,
            "used_chars": self.used_chars,
            "max_tokens": self.max_tokens,
            "used_tokens": self.used_tokens,
            "dropped_items": self.dropped_items,
            "truncated_items": self.truncated_items,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class ContextBundleV2:
    bundle_id: str
    content: str
    items: list[ContextItem]
    warnings: list[str]
    budget_report: ContextBudgetReport
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        content: str,
        items: list[ContextItem],
        warnings: list[str],
        budget_report: ContextBudgetReport,
        metadata: dict[str, Any] | None = None,
    ) -> ContextBundleV2:
        return cls(
            bundle_id=new_id("ctxb"),
            content=content,
            items=items,
            warnings=warnings,
            budget_report=budget_report,
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle_id": self.bundle_id,
            "content": self.content,
            "items": [item.to_dict() for item in self.items],
            "warnings": self.warnings,
            "budget_report": self.budget_report.to_dict(),
            "metadata": self.metadata,
        }
