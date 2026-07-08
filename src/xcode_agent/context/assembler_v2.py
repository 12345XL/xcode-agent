from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from xcode_agent.agent.actions import AgentTask
from xcode_agent.agent.observations import AgentObservation
from xcode_agent.context.budget import ContextBudget
from xcode_agent.context.compressor import ContextCompressor
from xcode_agent.context.models_v2 import (
    ContextBudgetReport,
    ContextBundleV2,
    ContextItem,
    ContextRequest,
)
from xcode_agent.context.ranker import ContextRanker
from xcode_agent.context.retriever import ContextRetriever

if TYPE_CHECKING:
    from xcode_agent.context.memory import ContextMemory, ContextMemoryItem
    from xcode_agent.planning.models import TaskPlan
    from xcode_agent.skills.model import Skill


class ContextAssemblerV2:
    def __init__(
        self,
        *,
        retriever: ContextRetriever | None = None,
        ranker: ContextRanker | None = None,
        compressor: ContextCompressor | None = None,
        budget: ContextBudget | None = None,
    ) -> None:
        self.retriever = retriever or ContextRetriever()
        self.ranker = ranker or ContextRanker()
        self.compressor = compressor or ContextCompressor()
        self.budget = budget or ContextBudget()

    def assemble(
        self,
        *,
        root: str | Path,
        task: AgentTask,
        plan: TaskPlan | None = None,
        selected_skills: list[Skill] | None = None,
        recent_observations: list[AgentObservation] | None = None,
        memory_items: list[ContextMemoryItem] | None = None,
        context_memory: ContextMemory | None = None,
        available_commands: list[str] | None = None,
    ) -> ContextBundleV2:
        combined_memory_items = list(memory_items or [])
        if context_memory is not None:
            combined_memory_items.extend(context_memory.list_recent(limit=10))
        request = ContextRequest.create(
            task=task,
            plan=plan,
            selected_skills=selected_skills or [],
            recent_observations=recent_observations or [],
            memory_items=combined_memory_items,
            available_commands=available_commands or [],
            budget=self.budget,
            metadata={"root": str(Path(root).resolve())},
        )
        items, warnings = self.retriever.retrieve(request, root=root)
        ranked = self.ranker.rank(items, request)
        content, selected_items, budget_report = self.compressor.compress(
            ranked,
            budget=request.budget,
        )
        return ContextBundleV2.create(
            content=content,
            items=selected_items,
            warnings=warnings,
            budget_report=budget_report,
            metadata={
                "request_id": request.request_id,
                "phase": "Phase D",
                "plan_id": plan.plan_id if plan else None,
                "selected_skill_ids": [skill.skill_id for skill in selected_skills or []],
            },
        )


__all__ = [
    "ContextAssemblerV2",
    "ContextBudgetReport",
    "ContextBundleV2",
    "ContextItem",
    "ContextRequest",
]
