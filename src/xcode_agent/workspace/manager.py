from __future__ import annotations

from pathlib import Path

from xcode_agent.workspace.errors import WorkspaceManagerError
from xcode_agent.workspace.path_guard import PathGuard
from xcode_agent.workspace.records import WorkspaceRecord
from xcode_agent.workspace.registry import WorkspaceRegistry
from xcode_agent.workspace.workspace import Workspace


class WorkspaceManager:
    def __init__(self, registry: WorkspaceRegistry) -> None:
        self.registry = registry

    @classmethod
    def for_root(cls, root: str | Path) -> WorkspaceManager:
        workspace = Workspace.init(root)
        return cls(WorkspaceRegistry(workspace.layout.state_dir / "workspaces.json"))

    def register(self, root: str | Path, *, name: str | None = None) -> WorkspaceRecord:
        root_path = Path(root).resolve()
        if not root_path.exists():
            raise WorkspaceManagerError(
                f"Workspace root not found: {root_path}",
                error_code="workspace.not_found",
            )
        PathGuard(root_path, allow_state_dir=True).resolve(".")
        workspace = Workspace.init(root_path)
        record = WorkspaceRecord.create(workspace.root, name=name)
        return self.registry.register(record)

    def list(self) -> list[WorkspaceRecord]:
        return self.registry.list()

    def inspect(self, workspace_id: str) -> dict[str, object]:
        record = self._require(workspace_id).touch()
        self.registry.update(record)
        health = self.health_check(record.workspace_id)
        return {**record.to_dict(), "health": health}

    def health_check(self, workspace_id: str) -> dict[str, object]:
        record = self._require(workspace_id)
        return {
            "exists": record.root.exists(),
            "state_exists": record.state_path.exists(),
            "config_exists": (record.state_path / "config.toml").exists(),
        }

    def cleanup(self, workspace_id: str, *, dry_run: bool = True) -> dict[str, object]:
        record = self._require(workspace_id)
        state_path = record.state_path.resolve()
        try:
            state_path.relative_to(record.root.resolve())
        except ValueError as exc:
            raise WorkspaceManagerError(
                "Refusing cleanup outside workspace.",
                error_code="workspace.cleanup_forbidden",
            ) from exc
        if state_path.name != ".xcode":
            raise WorkspaceManagerError(
                "Cleanup is limited to .xcode state.",
                error_code="workspace.cleanup_forbidden",
            )
        targets = [
            state_path / "checkpoints",
            state_path / "traces",
            state_path / "memory",
            state_path / "tasks",
        ]
        existing = [path for path in targets if path.exists()]
        if not dry_run:
            for path in existing:
                for child in sorted(path.rglob("*"), reverse=True):
                    if child.is_file():
                        child.unlink()
                    elif child.is_dir():
                        child.rmdir()
        return {
            "workspace_id": workspace_id,
            "dry_run": dry_run,
            "targets": [str(path) for path in existing],
        }

    def _require(self, workspace_id: str) -> WorkspaceRecord:
        record = self.registry.get(workspace_id)
        if record is None:
            raise WorkspaceManagerError(
                f"Workspace not found: {workspace_id}",
                error_code="workspace.not_found",
            )
        return record

