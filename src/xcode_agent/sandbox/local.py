from __future__ import annotations

import os
import subprocess
import time

from xcode_agent.sandbox.policies import sandbox_allows_command
from xcode_agent.sandbox.runner import SandboxRunRequest, SandboxRunResult


class LocalSandboxRunner:
    def run(self, request: SandboxRunRequest) -> SandboxRunResult:
        start = time.perf_counter()
        allowed, error_code = sandbox_allows_command(request.profile, request.command)
        if not allowed:
            return SandboxRunResult(
                exit_code=1,
                stdout="",
                stderr=error_code or "sandbox policy denied command",
                duration_ms=0,
                error_code=error_code or "sandbox.policy_denied",
                metadata={"profile": request.profile.name},
            )
        try:
            completed = subprocess.run(
                request.command,
                cwd=request.cwd,
                env={**os.environ, **request.env},
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=request.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return SandboxRunResult(
                exit_code=124,
                stdout=exc.stdout or "",
                stderr=exc.stderr or "sandbox command timed out",
                duration_ms=_duration_ms(start),
                error_code="sandbox.timeout",
                metadata={"profile": request.profile.name},
            )
        error_code = None if completed.returncode == 0 else "sandbox.command_failed"
        return SandboxRunResult(
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            duration_ms=_duration_ms(start),
            error_code=error_code,
            metadata={"profile": request.profile.name},
        )


def _duration_ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)

