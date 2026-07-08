from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from xcode_agent.agent.actions import AgentAction
from xcode_agent.agent.observations import AgentObservation
from xcode_agent.agent.state import AgentStatus
from xcode_agent.core.ids import new_id


@dataclass(frozen=True)
class AgentStep:
    step_id: str
    run_id: str
    index: int
    state_before: AgentStatus
    action: AgentAction | None
    observation: AgentObservation | None
    state_after: AgentStatus
    created_at: datetime
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        run_id: str,
        index: int,
        state_before: AgentStatus,
        action: AgentAction | None,
        observation: AgentObservation | None,
        state_after: AgentStatus,
        created_at: datetime,
        metadata: dict[str, Any] | None = None,
    ) -> AgentStep:
        return cls(
            step_id=new_id("step"),
            run_id=run_id,
            index=index,
            state_before=state_before,
            action=action,
            observation=observation,
            state_after=state_after,
            created_at=created_at,
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "run_id": self.run_id,
            "index": self.index,
            "state_before": self.state_before.value,
            "action": self.action.to_dict() if self.action else None,
            "observation": self.observation.to_dict() if self.observation else None,
            "state_after": self.state_after.value,
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class AgentRunResult:
    run_id: str
    task_id: str
    status: Literal["ok", "error", "cancelled"]
    final_message: str
    steps: list[AgentStep]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "task_id": self.task_id,
            "status": self.status,
            "final_message": self.final_message,
            "steps": [step.to_dict() for step in self.steps],
            "metadata": self.metadata,
        }
