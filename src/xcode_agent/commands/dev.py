from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.execution_context import ExecutionContext

_RUN_SCHEMA = {
    "type": "object",
    "properties": {
        "command": {"type": "array", "items": {"type": "string"}},
        "exit_code": {"type": "integer"},
        "stdout": {"type": "string"},
        "stderr": {"type": "string"},
    },
    "required": ["command", "exit_code", "stdout", "stderr"],
    "additionalProperties": False,
}


def _paths_input_schema(description: str) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "paths": {
                "type": "array",
                "description": description,
                "items": {"type": "string"},
            }
        },
        "additionalProperties": False,
    }


class GitDiffCommand(Command):
    name = "git.diff"
    description = "Show git diff for the workspace."
    requires_workspace = True
    path_fields = ("paths",)
    input_schema = _paths_input_schema(
        "Optional workspace file paths for git diff. Omit paths for the full diff."
    )
    output_schema = _RUN_SCHEMA
    timeout_seconds = 30

    def execute(
        self,
        event_stream: EventStream | None = None,
        paths: list[str] | None = None,
        execution_context: ExecutionContext | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        command = ["git", "diff", "--", *(paths or [])]
        return _run_fixed_command(self.name, command, execution_context)


class RunCompileallCommand(Command):
    name = "run.compileall"
    description = "Run python compileall over source and tests."
    requires_workspace = True
    path_fields = ("paths",)
    input_schema = _paths_input_schema(
        "Optional Python paths. Prefer ['src', 'tests']; avoid ['.'] because examples "
        "may contain intentionally broken fixtures."
    )
    output_schema = _RUN_SCHEMA
    timeout_seconds = 120

    def execute(
        self,
        event_stream: EventStream | None = None,
        paths: list[str] | None = None,
        execution_context: ExecutionContext | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        command = [sys.executable, "-m", "compileall", "-q", *(paths or ["src", "tests"])]
        return _run_fixed_command(self.name, command, execution_context, timeout=120)


class RunPytestCommand(Command):
    name = "run.pytest"
    description = "Run pytest for the workspace."
    requires_workspace = True
    path_fields = ("paths",)
    input_schema = _paths_input_schema(
        "Optional pytest target paths. Prefer ['tests'] for the project suite; avoid "
        "['.'] because examples may contain intentionally broken fixtures."
    )
    output_schema = _RUN_SCHEMA
    timeout_seconds = 180

    def execute(
        self,
        event_stream: EventStream | None = None,
        paths: list[str] | None = None,
        execution_context: ExecutionContext | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        command = [sys.executable, "-m", "pytest", "-q", *(paths or [])]
        return _run_fixed_command(self.name, command, execution_context, timeout=180)


class RunRuffCommand(Command):
    name = "run.ruff"
    description = "Run ruff check for the workspace."
    requires_workspace = True
    path_fields = ("paths",)
    input_schema = _paths_input_schema(
        "Optional ruff target paths. Prefer ['src', 'tests']; avoid ['.'] because "
        "reference projects may not follow this repo's lint rules."
    )
    output_schema = _RUN_SCHEMA
    timeout_seconds = 120

    def execute(
        self,
        event_stream: EventStream | None = None,
        paths: list[str] | None = None,
        execution_context: ExecutionContext | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        command = [sys.executable, "-m", "ruff", "check", *(paths or ["."])]
        return _run_fixed_command(self.name, command, execution_context, timeout=120)


def _run_fixed_command(
    command_name: str,
    command: list[str],
    context: ExecutionContext | None,
    *,
    timeout: float | None = None,
) -> CommandResult:
    if context is None:
        raise RuntimeError(f"{command_name} requires SessionRuntime ExecutionContext")
    if context.workspace is None:
        raise RuntimeError(f"{command_name} requires a workspace")

    cwd = context.cwd or context.workspace
    env = {**os.environ, **dict(context.env)}
    env.setdefault("PYTHONIOENCODING", "utf-8")
    completed = subprocess.run(
        command,
        cwd=Path(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    content = {
        "command": command,
        "exit_code": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }
    if completed.returncode == 0:
        return CommandResult(ok=True, content=content, metadata={"exit_code": 0})
    return CommandResult(
        ok=False,
        content={
            **content,
            "error": f"{command_name} exited with code {completed.returncode}",
        },
        metadata={
            "exit_code": completed.returncode,
            "error_code": f"{command_name}.failed",
        },
    )
