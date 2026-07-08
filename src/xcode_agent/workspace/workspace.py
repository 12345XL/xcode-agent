from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from xcode_agent.core.event_stream import EventStream
from xcode_agent.workspace.layout import WorkspaceLayout
from xcode_agent.workspace.path_guard import PathGuard


@dataclass(frozen=True)
class Workspace:
    root: Path
    layout: WorkspaceLayout
    path_guard: PathGuard

    @classmethod
    def load(cls, root: str | Path) -> Workspace:
        root_path = Path(root).resolve()
        if not root_path.exists():
            raise FileNotFoundError(f"Workspace root does not exist: {root_path}")
        layout = WorkspaceLayout(root_path)
        return cls(root=root_path, layout=layout, path_guard=PathGuard(root_path))

    @classmethod
    def init(cls, root: str | Path, event_stream: EventStream | None = None) -> Workspace:
        ws = cls.load(root)
        ws.layout.ensure()
        if event_stream is not None:
            event_stream.emit(
                "workspace.initialized",
                {"root": str(ws.root), "state_dir": str(ws.layout.state_dir)},
            )
        return ws

    def info(self) -> dict[str, str]:
        return {
            "root": str(self.root),
            "state_dir": str(self.layout.state_dir),
            "config_path": str(self.layout.config_path),
        }
