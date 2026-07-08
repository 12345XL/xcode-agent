from __future__ import annotations

from pathlib import Path
from typing import Any

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.editing.transaction import PatchOperationResult, PatchTransaction
from xcode_agent.events.event_bus import EventBus
from xcode_agent.locks import LockError, LockStore
from xcode_agent.locks.patch_lock import PATCH_APPLY_LOCK

_CREATE_PATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "patch_id": {"type": "string"},
        "relative_path": {"type": "string"},
        "before_sha256": {"type": "string"},
        "after_sha256": {"type": "string"},
        "diff": {"type": "string"},
        "status": {"type": "string"},
    },
    "required": [
        "patch_id",
        "relative_path",
        "before_sha256",
        "after_sha256",
        "diff",
        "status",
    ],
    "additionalProperties": False,
}

_PREVIEW_PATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "patch_id": {"type": "string"},
        "relative_path": {"type": "string"},
        "diff": {"type": "string"},
    },
    "required": ["patch_id", "relative_path", "diff"],
    "additionalProperties": False,
}

_APPLY_PATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "patch_id": {"type": "string"},
        "record_id": {"type": "string"},
        "relative_path": {"type": "string"},
        "before_sha256": {"type": "string"},
        "after_sha256": {"type": "string"},
        "status": {"type": "string"},
    },
    "required": [
        "patch_id",
        "record_id",
        "relative_path",
        "before_sha256",
        "after_sha256",
        "status",
    ],
    "additionalProperties": False,
}

_ROLLBACK_PATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "patch_id": {"type": "string"},
        "record_id": {"type": "string"},
        "relative_path": {"type": "string"},
        "status": {"type": "string"},
    },
    "required": ["patch_id", "record_id", "relative_path", "status"],
    "additionalProperties": False,
}

_CREATE_PATCH_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {"type": "string"},
        "content": {"type": "string"},
        "content_file": {"type": "string"},
    },
    "required": ["path"],
    "additionalProperties": False,
}

_PATCH_ID_INPUT_SCHEMA = {
    "type": "object",
    "properties": {"patch_id": {"type": "string"}},
    "required": ["patch_id"],
    "additionalProperties": False,
}


class CreatePatchCommand(Command):
    name = "patch.create"
    description = "Create a safe patch proposal without modifying the target file."
    requires_workspace = True
    path_fields = ("path",)
    input_schema = _CREATE_PATCH_INPUT_SCHEMA
    output_schema = _CREATE_PATCH_SCHEMA

    def execute(
        self,
        event_stream: EventStream | None = None,
        path: str | Path = "",
        content: str | None = None,
        content_file: str | Path | None = None,
        execution_context: ExecutionContext | None = None,
        event_bus: EventBus | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        context = _require_context(execution_context, self.name)
        new_content = _resolve_content(content=content, content_file=content_file)
        result = PatchTransaction(
            workspace_root=_require_workspace(context),
            event_bus=event_bus,
        ).create_patch(path=path, new_content=new_content, context=context)
        return _command_result(result)


class DiffPreviewCommand(Command):
    name = "patch.preview"
    description = "Preview a previously created patch diff."
    requires_workspace = True
    input_schema = _PATCH_ID_INPUT_SCHEMA
    output_schema = _PREVIEW_PATCH_SCHEMA

    def execute(
        self,
        event_stream: EventStream | None = None,
        patch_id: str = "",
        execution_context: ExecutionContext | None = None,
        event_bus: EventBus | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        context = _require_context(execution_context, self.name)
        result = PatchTransaction(
            workspace_root=_require_workspace(context),
            event_bus=event_bus,
        ).preview_diff(patch_id=patch_id, context=context)
        return _command_result(result)


class ApplyPatchCommand(Command):
    name = "patch.apply"
    description = "Apply a patch after workspace, snapshot, hash, and mtime checks."
    requires_workspace = True
    input_schema = _PATCH_ID_INPUT_SCHEMA
    output_schema = _APPLY_PATCH_SCHEMA

    def execute(
        self,
        event_stream: EventStream | None = None,
        patch_id: str = "",
        execution_context: ExecutionContext | None = None,
        event_bus: EventBus | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        context = _require_context(execution_context, self.name)
        workspace_root = _require_workspace(context)
        try:
            with LockStore(workspace_root).hold(
                PATCH_APPLY_LOCK,
                owner_run_id=context.metadata.get("agent_run_id"),
                metadata={"patch_id": patch_id},
            ):
                result = PatchTransaction(
                    workspace_root=workspace_root,
                    event_bus=event_bus,
                ).apply_patch(patch_id=patch_id, context=context)
        except LockError as exc:
            return CommandResult(
                ok=False,
                content={"error": str(exc), "reason": exc.error_code},
                metadata={"error_code": exc.error_code, "patch_id": patch_id},
            )
        return _command_result(result)


class RollbackPatchCommand(Command):
    name = "patch.rollback"
    description = "Rollback an applied patch using its stored original content."
    requires_workspace = True
    input_schema = _PATCH_ID_INPUT_SCHEMA
    output_schema = _ROLLBACK_PATCH_SCHEMA

    def execute(
        self,
        event_stream: EventStream | None = None,
        patch_id: str = "",
        execution_context: ExecutionContext | None = None,
        event_bus: EventBus | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        context = _require_context(execution_context, self.name)
        result = PatchTransaction(
            workspace_root=_require_workspace(context),
            event_bus=event_bus,
        ).rollback_patch(patch_id=patch_id, context=context)
        return _command_result(result)


def _command_result(result: PatchOperationResult) -> CommandResult:
    return CommandResult(ok=result.ok, content=result.content, metadata=result.metadata)


def _require_context(context: ExecutionContext | None, command_name: str) -> ExecutionContext:
    if context is None:
        raise RuntimeError(f"{command_name} requires SessionRuntime ExecutionContext")
    return context


def _require_workspace(context: ExecutionContext) -> Path:
    if context.workspace is None:
        raise RuntimeError("Patch commands require a workspace")
    return context.workspace


def _resolve_content(content: str | None, content_file: str | Path | None) -> str:
    if content is not None:
        return content
    if content_file is not None:
        return Path(content_file).read_text(encoding="utf-8")
    raise RuntimeError("patch.create requires content or content_file")
