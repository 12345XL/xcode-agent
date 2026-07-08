from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from xcode_agent.core.errors import PathSecurityError


@dataclass(frozen=True)
class PathGuard:
    root: Path
    allow_state_dir: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", self.root.resolve())

    def resolve(self, user_path: str | Path) -> Path:
        candidate = Path(user_path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        self._check_inside_root(resolved)
        self._check_denied_parts(resolved)
        return resolved

    def _check_inside_root(self, path: Path) -> None:
        try:
            path.relative_to(self.root)
        except ValueError as exc:
            raise PathSecurityError(f"Path escapes workspace: {path}") from exc

    def _check_denied_parts(self, path: Path) -> None:
        rel = path.relative_to(self.root)
        parts = rel.parts
        if ".git" in parts:
            raise PathSecurityError(f"Access to .git internals is denied: {rel}")
        if not self.allow_state_dir and parts and parts[0] == ".xcode":
            raise PathSecurityError(f"Access to .xcode state is denied by default: {rel}")
        name = path.name
        if name == ".env" or name.startswith(".env."):
            raise PathSecurityError(f"Access to environment files is denied: {rel}")
