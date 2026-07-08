from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from xcode_agent.core.ids import new_id
from xcode_agent.editing.snapshot import FileSnapshot


@dataclass(frozen=True)
class Patch:
    patch_id: str
    workspace_root: str
    relative_path: str
    before_sha256: str
    before_mtime_ns: int | None
    before_size_bytes: int
    after_sha256: str
    created_at: str
    unified_diff: str
    original_content: str
    new_content: str
    snapshot_read_mode: str
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        snapshot: FileSnapshot,
        new_content: str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> Patch:
        return cls(
            patch_id=new_id("patch"),
            workspace_root=snapshot.workspace_root,
            relative_path=snapshot.relative_path,
            before_sha256=snapshot.sha256,
            before_mtime_ns=snapshot.mtime_ns,
            before_size_bytes=snapshot.size_bytes,
            after_sha256=sha256(new_content.encode("utf-8")).hexdigest(),
            created_at=datetime.now(UTC).isoformat(),
            unified_diff="",
            original_content=snapshot.content or "",
            new_content=new_content,
            snapshot_read_mode=snapshot.read_mode,
            metadata=metadata or {},
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Patch:
        return cls(
            patch_id=str(data["patch_id"]),
            workspace_root=str(data["workspace_root"]),
            relative_path=str(data["relative_path"]),
            before_sha256=str(data["before_sha256"]),
            before_mtime_ns=data["before_mtime_ns"]
            if data["before_mtime_ns"] is None
            else int(data["before_mtime_ns"]),
            before_size_bytes=int(data["before_size_bytes"]),
            after_sha256=str(data["after_sha256"]),
            created_at=str(data["created_at"]),
            unified_diff=str(data["unified_diff"]),
            original_content=str(data["original_content"]),
            new_content=str(data["new_content"]),
            snapshot_read_mode=str(data["snapshot_read_mode"]),
            metadata=dict(data.get("metadata", {})),
        )

    def with_diff(self, diff: str) -> Patch:
        return Patch(
            patch_id=self.patch_id,
            workspace_root=self.workspace_root,
            relative_path=self.relative_path,
            before_sha256=self.before_sha256,
            before_mtime_ns=self.before_mtime_ns,
            before_size_bytes=self.before_size_bytes,
            after_sha256=self.after_sha256,
            created_at=self.created_at,
            unified_diff=diff,
            original_content=self.original_content,
            new_content=self.new_content,
            snapshot_read_mode=self.snapshot_read_mode,
            metadata=self.metadata,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PatchStore:
    def __init__(self, workspace_root: str | Path) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.patches_dir = self.workspace_root / ".xcode" / "patches"
        self.patches_dir.mkdir(parents=True, exist_ok=True)

    def save(self, patch: Patch) -> None:
        path = self.path_for(patch.patch_id)
        path.write_text(
            json.dumps(patch.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def load(self, patch_id: str) -> Patch:
        path = self.path_for(patch_id)
        if not path.exists():
            raise FileNotFoundError(f"Patch not found: {patch_id}")
        return Patch.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def path_for(self, patch_id: str) -> Path:
        return self.patches_dir / f"{patch_id}.json"
