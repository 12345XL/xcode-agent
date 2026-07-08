from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from xcode_agent.agent.actions import AgentAction
from xcode_agent.agent.observations import AgentObservation
from xcode_agent.agent.state import AgentStatus
from xcode_agent.core.ids import new_id
from xcode_agent.workspace.workspace import Workspace


@dataclass(frozen=True)
class AgentCheckpoint:
    checkpoint_id: str
    run_id: str
    task_id: str
    step_index: int
    status: AgentStatus
    message_history_summary: str
    last_action: AgentAction | None = None
    last_observation: AgentObservation | None = None
    open_patch_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        run_id: str,
        task_id: str,
        step_index: int,
        status: AgentStatus,
        message_history_summary: str,
        last_action: AgentAction | None = None,
        last_observation: AgentObservation | None = None,
        open_patch_ids: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AgentCheckpoint:
        return cls(
            checkpoint_id=new_id("chk"),
            run_id=run_id,
            task_id=task_id,
            step_index=step_index,
            status=status,
            message_history_summary=message_history_summary,
            last_action=last_action,
            last_observation=last_observation,
            open_patch_ids=open_patch_ids or [],
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "run_id": self.run_id,
            "task_id": self.task_id,
            "step_index": self.step_index,
            "status": self.status.value,
            "message_history_summary": self.message_history_summary,
            "last_action": self.last_action.to_dict() if self.last_action else None,
            "last_observation": (
                self.last_observation.to_dict() if self.last_observation else None
            ),
            "open_patch_ids": self.open_patch_ids,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentCheckpoint:
        return cls(
            checkpoint_id=str(data["checkpoint_id"]),
            run_id=str(data["run_id"]),
            task_id=str(data["task_id"]),
            step_index=int(data["step_index"]),
            status=AgentStatus(str(data["status"])),
            message_history_summary=str(data["message_history_summary"]),
            last_action=None,
            last_observation=None,
            open_patch_ids=list(data.get("open_patch_ids", [])),
            metadata=dict(data.get("metadata", {})),
        )


class CheckpointStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.checkpoints_dir = Workspace.load(self.root).layout.checkpoints_dir
        self.checkpoints_dir.mkdir(parents=True, exist_ok=True)

    def save(self, checkpoint: AgentCheckpoint) -> Path:
        run_dir = self.checkpoints_dir / checkpoint.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / f"checkpoint-{checkpoint.step_index:04d}.json"
        path.write_text(
            json.dumps(checkpoint.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def load_latest(self, run_id: str) -> AgentCheckpoint | None:
        run_dir = self.checkpoints_dir / run_id
        if not run_dir.exists():
            return None
        paths = sorted(run_dir.glob("checkpoint-*.json"))
        if not paths:
            return None
        data = json.loads(paths[-1].read_text(encoding="utf-8"))
        return AgentCheckpoint.from_dict(data)
