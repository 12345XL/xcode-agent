from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


class WorkspaceScopeError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.error_code = "permission.denied"


@dataclass(frozen=True)
class WorkspaceScopeResolver:
    def resolve_workspace(self, workspace: str | Path | None) -> Path:
        if workspace is None:
            raise WorkspaceScopeError("Workspace is required")
        resolved = Path(workspace).resolve()
        if not resolved.exists():
            raise WorkspaceScopeError(f"Workspace does not exist: {resolved}")
        if not resolved.is_dir():
            raise WorkspaceScopeError(f"Workspace is not a directory: {resolved}")
        return resolved

    def resolve_cwd(self, workspace: str | Path | None, cwd: str | Path | None) -> Path:
        workspace_path = self.resolve_workspace(workspace)
        if cwd is None:
            return workspace_path
        candidate = Path(cwd)
        if not candidate.is_absolute():
            candidate = workspace_path / candidate
        resolved = candidate.resolve()
        self._ensure_inside(workspace_path, resolved, "cwd escapes workspace")
        return resolved

    def resolve_path(
        self,
        workspace: str | Path | None,
        user_path: str | Path,
        cwd: str | Path | None = None,
    ) -> Path:
        workspace_path = self.resolve_workspace(workspace)
        cwd_path = self.resolve_cwd(workspace_path, cwd)
        candidate = Path(user_path)
        if not candidate.is_absolute():
            candidate = cwd_path / candidate
        resolved = candidate.resolve()
        self._ensure_inside(workspace_path, resolved, "path escapes workspace")
        return resolved

    def _ensure_inside(self, workspace: Path, path: Path, reason: str) -> None:
        try:
            path.relative_to(workspace)
        except ValueError as exc:
            raise WorkspaceScopeError(f"{reason}: {path}") from exc
