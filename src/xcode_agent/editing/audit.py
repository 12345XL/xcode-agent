from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from xcode_agent.core.ids import new_id
from xcode_agent.storage.jsonl_store import JsonlStore


@dataclass(frozen=True)
class PatchRecord:
    record_id: str
    patch_id: str
    turn_id: str
    command_name: str
    workspace_root: str
    relative_path: str
    operation: str
    status: str
    before_sha256: str | None
    after_sha256: str | None
    before_mtime_ns: int | None
    after_mtime_ns: int | None
    timestamp: str
    error_code: str | None = None
    reason: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        patch_id: str,
        turn_id: str,
        command_name: str,
        workspace_root: str,
        relative_path: str,
        operation: str,
        status: str,
        before_sha256: str | None,
        after_sha256: str | None,
        before_mtime_ns: int | None,
        after_mtime_ns: int | None,
        error_code: str | None = None,
        reason: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PatchRecord:
        return cls(
            record_id=new_id("prec"),
            patch_id=patch_id,
            turn_id=turn_id,
            command_name=command_name,
            workspace_root=workspace_root,
            relative_path=relative_path,
            operation=operation,
            status=status,
            before_sha256=before_sha256,
            after_sha256=after_sha256,
            before_mtime_ns=before_mtime_ns,
            after_mtime_ns=after_mtime_ns,
            timestamp=datetime.now(UTC).isoformat(),
            error_code=error_code,
            reason=reason,
            metadata=metadata or {},
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PatchRecord:
        return cls(**data)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PatchAuditStore:
    def __init__(self, workspace_root: str | Path) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.audit_dir = self.workspace_root / ".xcode" / "audit"
        self.audit_dir.mkdir(parents=True, exist_ok=True)
        self.store = JsonlStore(self.audit_dir / "patch_records.jsonl")

    def append(self, record: PatchRecord) -> None:
        self.store.append(record.to_dict())

    def read_all(self) -> list[PatchRecord]:
        return [PatchRecord.from_dict(row) for row in self.store.read_all()]
