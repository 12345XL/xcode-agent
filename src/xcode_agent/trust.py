from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from xcode_agent.config import default_user_config_dir

TRUST_STORE_VERSION = 1


class WorkspaceTrustStore:
    """Persist the workspaces that a user has explicitly trusted."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = (
            Path(path).expanduser().resolve()
            if path is not None
            else default_user_config_dir() / "trusted_workspaces.json"
        )

    def is_trusted(self, workspace: str | Path) -> bool:
        return _workspace_key(workspace) in self._trusted_workspaces()

    def trust(self, workspace: str | Path) -> None:
        trusted = self._trusted_workspaces()
        trusted.add(_workspace_key(workspace))
        self._write(trusted)

    def revoke(self, workspace: str | Path) -> None:
        trusted = self._trusted_workspaces()
        trusted.discard(_workspace_key(workspace))
        self._write(trusted)

    def _trusted_workspaces(self) -> set[str]:
        if not self.path.exists():
            return set()
        try:
            data: Any = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return set()
        if not isinstance(data, dict):
            return set()
        entries = data.get("trusted_workspaces", [])
        if not isinstance(entries, list):
            return set()
        return {entry for entry in entries if isinstance(entry, str)}

    def _write(self, trusted: set[str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": TRUST_STORE_VERSION,
            "trusted_workspaces": sorted(trusted),
        }
        temporary = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)


def _workspace_key(workspace: str | Path) -> str:
    resolved = str(Path(workspace).expanduser().resolve())
    return os.path.normcase(resolved)
