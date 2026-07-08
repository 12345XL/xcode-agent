from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from xcode_agent.agent.state import AgentStatus
from xcode_agent.core.ids import new_id


def utc_now() -> datetime:
    return datetime.now(UTC)


def _path_to_str(path: Path | None) -> str | None:
    return str(path) if path is not None else None


@dataclass(frozen=True)
class AgentTask:
    task_id: str
    text: str
    workspace: Path | None = None
    created_at: datetime = field(default_factory=utc_now)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        text: str,
        *,
        workspace: str | Path | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AgentTask:
        return cls(
            task_id=new_id("task"),
            text=text,
            workspace=Path(workspace).resolve() if workspace is not None else None,
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "text": self.text,
            "workspace": _path_to_str(self.workspace),
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class AgentRun:
    run_id: str
    task_id: str
    status: AgentStatus
    started_at: datetime
    ended_at: datetime | None = None
    step_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def start(cls, task_id: str, *, metadata: dict[str, Any] | None = None) -> AgentRun:
        return cls(
            run_id=new_id("run"),
            task_id=task_id,
            status=AgentStatus.INITIALIZING,
            started_at=utc_now(),
            metadata=metadata or {},
        )

    def complete(self, status: AgentStatus, *, step_count: int) -> AgentRun:
        return AgentRun(
            run_id=self.run_id,
            task_id=self.task_id,
            status=status,
            started_at=self.started_at,
            ended_at=utc_now(),
            step_count=step_count,
            metadata=self.metadata,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "task_id": self.task_id,
            "status": self.status.value,
            "started_at": self.started_at.isoformat(),
            "ended_at": self.ended_at.isoformat() if self.ended_at is not None else None,
            "step_count": self.step_count,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class AgentAction:
    action_id: str
    type: Literal["call_tool", "finish", "ask_user"]
    command_name: str | None = None
    args: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def call_tool(
        cls,
        command_name: str,
        args: dict[str, Any] | None = None,
        *,
        rationale: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AgentAction:
        return cls(
            action_id=new_id("act"),
            type="call_tool",
            command_name=command_name,
            args=args or {},
            rationale=rationale,
            metadata=metadata or {},
        )

    @classmethod
    def finish(
        cls,
        final_message: str,
        *,
        rationale: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AgentAction:
        return cls(
            action_id=new_id("act"),
            type="finish",
            args={"final_message": final_message},
            rationale=rationale,
            metadata=metadata or {},
        )

    def final_message(self) -> str:
        return str(self.args.get("final_message", ""))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
