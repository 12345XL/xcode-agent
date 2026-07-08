from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from xcode_agent.core.ids import new_id

ApprovalState = Literal["approved", "denied", "pending"]


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class ApprovalRequest:
    approval_id: str
    operation: str
    risk_level: str
    command_name: str | None
    patch_id: str | None
    reason: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=utc_now)

    @classmethod
    def create(
        cls,
        *,
        operation: str,
        risk_level: str,
        command_name: str | None = None,
        patch_id: str | None = None,
        reason: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> ApprovalRequest:
        return cls(
            approval_id=new_id("appr"),
            operation=operation,
            risk_level=risk_level,
            command_name=command_name,
            patch_id=patch_id,
            reason=reason,
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "operation": self.operation,
            "risk_level": self.risk_level,
            "command_name": self.command_name,
            "patch_id": self.patch_id,
            "reason": self.reason,
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ApprovalRequest:
        return cls(
            approval_id=str(data["approval_id"]),
            operation=str(data["operation"]),
            risk_level=str(data["risk_level"]),
            command_name=data.get("command_name"),
            patch_id=data.get("patch_id"),
            reason=str(data.get("reason", "")),
            metadata=dict(data.get("metadata", {})),
            created_at=(
                datetime.fromisoformat(str(data["created_at"]))
                if data.get("created_at")
                else utc_now()
            ),
        )


@dataclass(frozen=True)
class ApprovalDecision:
    approval_id: str
    decision: Literal["approved", "denied"]
    decided_at: datetime
    reason: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        approval_id: str,
        decision: Literal["approved", "denied"],
        *,
        reason: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ApprovalDecision:
        return cls(
            approval_id=approval_id,
            decision=decision,
            decided_at=utc_now(),
            reason=reason,
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "decision": self.decision,
            "decided_at": self.decided_at.isoformat(),
            "reason": self.reason,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ApprovalDecision:
        return cls(
            approval_id=str(data["approval_id"]),
            decision=data["decision"],
            decided_at=datetime.fromisoformat(str(data["decided_at"])),
            reason=data.get("reason"),
            metadata=dict(data.get("metadata", {})),
        )
