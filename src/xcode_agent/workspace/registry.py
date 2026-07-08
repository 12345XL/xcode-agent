from __future__ import annotations

import json
from pathlib import Path

from xcode_agent.workspace.errors import WorkspaceManagerError
from xcode_agent.workspace.records import WorkspaceRecord


class WorkspaceRegistry:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def register(self, record: WorkspaceRecord) -> WorkspaceRecord:
        records = [item for item in self.list() if item.root != record.root]
        records.append(record)
        self._write(records)
        return record

    def list(self) -> list[WorkspaceRecord]:
        if not self.path.exists():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise WorkspaceManagerError(
                "Workspace registry must be a list.",
                error_code="workspace.registry_invalid",
            )
        return [WorkspaceRecord.from_dict(item) for item in data]

    def get(self, workspace_id: str) -> WorkspaceRecord | None:
        for record in self.list():
            if record.workspace_id == workspace_id:
                return record
        return None

    def update(self, record: WorkspaceRecord) -> None:
        records = [
            record if item.workspace_id == record.workspace_id else item
            for item in self.list()
        ]
        self._write(records)

    def _write(self, records: list[WorkspaceRecord]) -> None:
        self.path.write_text(
            json.dumps([record.to_dict() for record in records], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
