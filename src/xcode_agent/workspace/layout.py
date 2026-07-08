from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WorkspaceLayout:
    root: Path

    @property
    def state_dir(self) -> Path:
        return self.root / ".xcode"

    @property
    def checkpoints_dir(self) -> Path:
        return self.state_dir / "checkpoints"

    @property
    def transcripts_dir(self) -> Path:
        return self.state_dir / "transcripts"

    @property
    def memory_dir(self) -> Path:
        return self.state_dir / "memory"

    @property
    def tasks_dir(self) -> Path:
        return self.state_dir / "tasks"

    @property
    def traces_dir(self) -> Path:
        return self.state_dir / "traces"

    @property
    def patches_dir(self) -> Path:
        return self.state_dir / "patches"

    @property
    def audit_dir(self) -> Path:
        return self.state_dir / "audit"

    @property
    def config_path(self) -> Path:
        return self.state_dir / "config.toml"

    def ensure(self) -> None:
        for directory in [
            self.state_dir,
            self.checkpoints_dir,
            self.transcripts_dir,
            self.memory_dir,
            self.tasks_dir,
            self.traces_dir,
            self.patches_dir,
            self.audit_dir,
        ]:
            directory.mkdir(parents=True, exist_ok=True)
        if not self.config_path.exists():
            self.config_path.write_text(
                "# Xcode Agent project config\n"
                "version = \"0.1\"\n"
                "permission_mode = \"default\"\n",
                encoding="utf-8",
            )
