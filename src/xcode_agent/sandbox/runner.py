from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from xcode_agent.platform.profiles import SandboxProfile


@dataclass(frozen=True)
class SandboxRunRequest:
    command: list[str]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    timeout_seconds: int = 30
    profile: SandboxProfile = field(default_factory=SandboxProfile.default)
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class SandboxRunResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    error_code: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and self.error_code is None


class SandboxRunner(Protocol):
    def run(self, request: SandboxRunRequest) -> SandboxRunResult:
        raise NotImplementedError

