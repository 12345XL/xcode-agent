from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from pathlib import Path

from xcode_agent.editing.errors import PatchError
from xcode_agent.permissions.workspace_scope import WorkspaceScopeError, WorkspaceScopeResolver


class SnapshotReadMode(StrEnum):
    FULL = "full"
    PARTIAL = "partial"
    METADATA_ONLY = "metadata_only"


@dataclass(frozen=True)
class FileSnapshot:
    workspace_root: str
    relative_path: str
    absolute_path: str
    exists: bool
    size_bytes: int
    mtime_ns: int | None
    sha256: str
    content: str | None
    read_mode: str
    created_at: str

    @classmethod
    def capture(
        cls,
        workspace_root: str | Path,
        path: str | Path,
        *,
        read_mode: SnapshotReadMode | str = SnapshotReadMode.FULL,
        scope_resolver: WorkspaceScopeResolver | None = None,
        max_bytes: int | None = None,
    ) -> FileSnapshot:
        mode = SnapshotReadMode(read_mode)
        resolver = scope_resolver or WorkspaceScopeResolver()
        try:
            root = resolver.resolve_workspace(workspace_root)
            absolute_path = resolver.resolve_path(root, path)
        except WorkspaceScopeError as exc:
            raise PatchError(exc.reason, "permission.denied") from exc
        _deny_state_paths(root, absolute_path)

        exists = absolute_path.exists()
        stat = absolute_path.stat() if exists else None
        raw_content = ""
        content: str | None = None
        if exists and mode != SnapshotReadMode.METADATA_ONLY:
            raw_content = absolute_path.read_text(encoding="utf-8")
            if mode == SnapshotReadMode.FULL:
                content = raw_content
            else:
                limit = max_bytes if max_bytes is not None else 0
                content = raw_content[:limit]
        elif not exists and mode == SnapshotReadMode.FULL:
            content = ""

        hash_source = raw_content if exists and mode != SnapshotReadMode.METADATA_ONLY else ""
        return cls(
            workspace_root=str(root),
            relative_path=absolute_path.relative_to(root).as_posix(),
            absolute_path=str(absolute_path),
            exists=exists,
            size_bytes=stat.st_size if stat is not None else 0,
            mtime_ns=stat.st_mtime_ns if stat is not None else None,
            sha256=sha256(hash_source.encode("utf-8")).hexdigest(),
            content=content,
            read_mode=mode.value,
            created_at=datetime.now(UTC).isoformat(),
        )

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> FileSnapshot:
        return cls(
            workspace_root=str(data["workspace_root"]),
            relative_path=str(data["relative_path"]),
            absolute_path=str(data["absolute_path"]),
            exists=bool(data["exists"]),
            size_bytes=int(data["size_bytes"]),
            mtime_ns=data["mtime_ns"] if data["mtime_ns"] is None else int(data["mtime_ns"]),
            sha256=str(data["sha256"]),
            content=data["content"] if data["content"] is None else str(data["content"]),
            read_mode=str(data["read_mode"]),
            created_at=str(data["created_at"]),
        )

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def is_full(self) -> bool:
        return self.read_mode == SnapshotReadMode.FULL.value

    def has_changed(self) -> bool:
        current = FileSnapshot.capture(self.workspace_root, self.relative_path)
        return current.sha256 != self.sha256 or current.mtime_ns != self.mtime_ns


def _deny_state_paths(workspace_root: Path, absolute_path: Path) -> None:
    relative = absolute_path.relative_to(workspace_root)
    if ".git" in relative.parts:
        raise PatchError(f"Access to .git internals is denied: {relative}", "permission.denied")
    if relative.parts and relative.parts[0] == ".xcode":
        raise PatchError(
            f"Access to .xcode state is denied by default: {relative}",
            "permission.denied",
        )
