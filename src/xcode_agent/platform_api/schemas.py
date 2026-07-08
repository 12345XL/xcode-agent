from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class APIResponse:
    ok: bool
    content: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "content": self.content, "metadata": self.metadata}


@dataclass(frozen=True)
class RunCreateRequest:
    task: str
    workspace: str
    plan: bool = True
    model_profile: str | None = None

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> RunCreateRequest:
        return cls(
            task=str(data["task"]),
            workspace=str(data.get("workspace", ".")),
            plan=bool(data.get("plan", True)),
            model_profile=(
                str(data["model_profile"]) if data.get("model_profile") is not None else None
            ),
        )


@dataclass(frozen=True)
class PatchApprovalRequest:
    workspace_id: str | None = None
    workspace: str | None = None
    apply: bool = False
    reason: str = ""

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> PatchApprovalRequest:
        return cls(
            workspace_id=(
                str(data["workspace_id"])
                if data.get("workspace_id") is not None
                else None
            ),
            workspace=str(data["workspace"]) if data.get("workspace") is not None else None,
            apply=bool(data.get("apply", False)),
            reason=str(data.get("reason", "")),
        )
