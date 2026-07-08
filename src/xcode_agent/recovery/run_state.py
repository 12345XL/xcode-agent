from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from xcode_agent.workspace.workspace import Workspace

if TYPE_CHECKING:
    from xcode_agent.agent.actions import AgentRun, AgentTask


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class RunState:
    run_id: str
    task_id: str | None
    task: str | None
    status: str
    workspace_root: str
    started_at: str | None = None
    ended_at: str | None = None
    step_count: int = 0
    model_profile: str | None = None
    latest_checkpoint_path: str | None = None
    pending_patch_ids: list[str] = field(default_factory=list)
    pending_approval_ids: list[str] = field(default_factory=list)
    error_code: str | None = None
    message: str | None = None
    resumable: bool = False
    resumable_reason: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunState:
        return cls(
            run_id=str(data["run_id"]),
            task_id=data.get("task_id"),
            task=data.get("task"),
            status=str(data.get("status", "unknown")),
            workspace_root=str(data.get("workspace_root", "")),
            started_at=data.get("started_at"),
            ended_at=data.get("ended_at"),
            step_count=int(data.get("step_count", 0)),
            model_profile=data.get("model_profile"),
            latest_checkpoint_path=data.get("latest_checkpoint_path"),
            pending_patch_ids=list(data.get("pending_patch_ids", [])),
            pending_approval_ids=list(data.get("pending_approval_ids", [])),
            error_code=data.get("error_code"),
            message=data.get("message"),
            resumable=bool(data.get("resumable", False)),
            resumable_reason=data.get("resumable_reason"),
            metadata=dict(data.get("metadata", {})),
        )


class RunStateStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.runs_dir = self.root / ".xcode" / "runs"

    def start_run(
        self,
        run: AgentRun,
        task: AgentTask,
        *,
        model_profile: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> RunState:
        self._ensure()
        state = RunState(
            run_id=run.run_id,
            task_id=task.task_id,
            task=task.text,
            status="running",
            workspace_root=str(self.root),
            started_at=run.started_at.isoformat(),
            model_profile=model_profile,
            metadata=metadata or {},
        )
        self.save(state)
        return state

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        step_count: int = 0,
        latest_checkpoint_path: str | Path | None = None,
        pending_patch_ids: list[str] | None = None,
        pending_approval_ids: list[str] | None = None,
        error_code: str | None = None,
        message: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> RunState:
        self._ensure()
        existing = self.get(run_id)
        state = RunState(
            run_id=run_id,
            task_id=existing.task_id if existing else None,
            task=existing.task if existing else None,
            status=status,
            workspace_root=str(self.root),
            started_at=existing.started_at if existing else None,
            ended_at=utc_now_iso(),
            step_count=step_count,
            model_profile=existing.model_profile if existing else None,
            latest_checkpoint_path=str(latest_checkpoint_path) if latest_checkpoint_path else None,
            pending_patch_ids=pending_patch_ids or [],
            pending_approval_ids=pending_approval_ids or [],
            error_code=error_code,
            message=message,
            resumable=status == "interrupted",
            resumable_reason="interrupted" if status == "interrupted" else None,
            metadata={**(existing.metadata if existing else {}), **(metadata or {})},
        )
        self.save(state)
        return state

    def mark_abandoned(self, run_id: str, *, reason: str | None = None) -> RunState:
        existing = self.require(run_id)
        state = RunState(
            **{
                **existing.to_dict(),
                "status": "abandoned",
                "ended_at": utc_now_iso(),
                "message": reason or "Run abandoned by user.",
                "resumable": False,
                "resumable_reason": "abandoned",
            }
        )
        self.save(state)
        return state

    def save(self, state: RunState) -> Path:
        self._ensure()
        path = self.path_for(state.run_id)
        temp_path = path.with_suffix(".json.tmp")
        temp_path.write_text(
            json.dumps(state.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temp_path, path)
        return path

    def get(self, run_id: str) -> RunState | None:
        path = self.path_for(run_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, KeyError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        try:
            return RunState.from_dict(data)
        except (KeyError, TypeError, ValueError):
            return None

    def require(self, run_id: str) -> RunState:
        state = self.get(run_id)
        if state is None:
            raise FileNotFoundError(f"Run state not found: {run_id}")
        return state

    def list(self, *, status: str | None = None) -> list[RunState]:
        if not self.runs_dir.exists():
            return []
        states = []
        for path in sorted(self.runs_dir.glob("*.json")):
            state = self.get(path.stem)
            if state is None:
                continue
            if status is None or state.status == status:
                states.append(state)
        return states

    def path_for(self, run_id: str) -> Path:
        return self.runs_dir / f"{run_id}.json"

    def _ensure(self) -> None:
        Workspace.load(self.root).layout.ensure()
        self.runs_dir.mkdir(parents=True, exist_ok=True)
