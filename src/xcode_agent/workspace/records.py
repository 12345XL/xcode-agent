from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from xcode_agent.core.ids import new_id


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class WorkspaceRecord:
    workspace_id: str
    root: Path
    name: str
    registered_at: datetime
    last_seen_at: datetime | None
    state_path: Path
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        root: str | Path,
        *,
        name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> WorkspaceRecord:
        root_path = Path(root).resolve()
        return cls(
            workspace_id=new_id("ws"),
            root=root_path,
            name=name or root_path.name or "workspace",
            registered_at=utc_now(),
            last_seen_at=None,
            state_path=root_path / ".xcode",
            metadata=metadata or {},
        )

    def touch(self) -> WorkspaceRecord:
        return WorkspaceRecord(
            workspace_id=self.workspace_id,
            root=self.root,
            name=self.name,
            registered_at=self.registered_at,
            last_seen_at=utc_now(),
            state_path=self.state_path,
            metadata=self.metadata,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "workspace_id": self.workspace_id,
            "root": str(self.root),
            "name": self.name,
            "registered_at": self.registered_at.isoformat(),
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
            "state_path": str(self.state_path),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkspaceRecord:
        return cls(
            workspace_id=str(data["workspace_id"]),
            root=Path(str(data["root"])).resolve(),
            name=str(data["name"]),
            registered_at=datetime.fromisoformat(str(data["registered_at"])),
            last_seen_at=(
                datetime.fromisoformat(str(data["last_seen_at"]))
                if data.get("last_seen_at")
                else None
            ),
            state_path=Path(str(data["state_path"])).resolve(),
            metadata=dict(data.get("metadata", {})),
        )

