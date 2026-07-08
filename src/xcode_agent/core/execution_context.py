from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PermissionState:
    policy: Mapping[str, Any] = field(default_factory=dict)
    approvals: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionContext:
    turn_id: str
    session_id: str | None
    command_name: str
    workspace: Path | None
    cwd: Path | None
    user_input: dict[str, Any]
    env: Mapping[str, str]
    permissions: PermissionState
    metadata: dict[str, Any]
