from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.editing.audit import PatchAuditStore, PatchRecord
from xcode_agent.editing.diff_preview import build_unified_diff
from xcode_agent.editing.errors import PatchError
from xcode_agent.editing.patch import Patch, PatchStore
from xcode_agent.editing.snapshot import FileSnapshot, SnapshotReadMode
from xcode_agent.events.event_bus import EventBus


@dataclass(frozen=True)
class PatchOperationResult:
    ok: bool
    content: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)


class PatchTransaction:
    def __init__(
        self,
        *,
        workspace_root: str | Path,
        event_bus: EventBus | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.event_bus = event_bus
        self.patch_store = PatchStore(self.workspace_root)
        self.audit_store = PatchAuditStore(self.workspace_root)

    def create_patch(
        self,
        *,
        path: str | Path,
        new_content: str,
        context: ExecutionContext,
    ) -> PatchOperationResult:
        self._emit(
            "patch.create.started",
            context,
            {"relative_path": str(path)},
        )
        try:
            snapshot = FileSnapshot.capture(self.workspace_root, path)
            self._emit(
                "patch.snapshot.created",
                context,
                {
                    "relative_path": snapshot.relative_path,
                    "sha256": snapshot.sha256,
                    "read_mode": snapshot.read_mode,
                },
            )
            if not snapshot.is_full():
                return self._failure(
                    context=context,
                    operation="create",
                    patch_id=None,
                    relative_path=snapshot.relative_path,
                    error_code="patch.partial_snapshot_denied",
                    reason="Patch creation requires a full snapshot",
                    event_type="patch.create.failed",
                )
            original_content = snapshot.content or ""
            if original_content == new_content:
                return self._failure(
                    context=context,
                    operation="create",
                    patch_id=None,
                    relative_path=snapshot.relative_path,
                    error_code="patch.no_changes",
                    reason="Patch has no changes",
                    event_type="patch.create.failed",
                    before_snapshot=snapshot,
                )

            patch = Patch.create(snapshot, new_content)
            patch = patch.with_diff(
                build_unified_diff(snapshot.relative_path, original_content, new_content)
            )
            self.patch_store.save(patch)
            self._emit(
                "patch.diff.generated",
                context,
                {"patch_id": patch.patch_id, "relative_path": patch.relative_path},
            )
            self._emit(
                "patch.created",
                context,
                {"patch_id": patch.patch_id, "relative_path": patch.relative_path},
            )
            return PatchOperationResult(
                ok=True,
                content={
                    "patch_id": patch.patch_id,
                    "relative_path": patch.relative_path,
                    "before_sha256": patch.before_sha256,
                    "after_sha256": patch.after_sha256,
                    "diff": patch.unified_diff,
                    "status": "created",
                },
                metadata={"patch_id": patch.patch_id},
            )
        except PatchError as exc:
            return self._failure(
                context=context,
                operation="create",
                patch_id=None,
                relative_path=str(path),
                error_code=exc.error_code,
                reason=str(exc),
                event_type="patch.create.failed",
            )
        except Exception as exc:
            return self._failure(
                context=context,
                operation="create",
                patch_id=None,
                relative_path=str(path),
                error_code="patch.create_failed",
                reason=str(exc),
                event_type="patch.create.failed",
            )

    def preview_diff(self, *, patch_id: str, context: ExecutionContext) -> PatchOperationResult:
        try:
            patch = self.patch_store.load(patch_id)
        except FileNotFoundError as exc:
            return self._failure(
                context=context,
                operation="preview",
                patch_id=patch_id,
                relative_path="",
                error_code="patch.not_found",
                reason=str(exc),
                event_type="patch.create.failed",
            )
        self._emit(
            "patch.diff.generated",
            context,
            {"patch_id": patch.patch_id, "relative_path": patch.relative_path},
        )
        return PatchOperationResult(
            ok=True,
            content={
                "patch_id": patch.patch_id,
                "relative_path": patch.relative_path,
                "diff": patch.unified_diff,
            },
            metadata={"patch_id": patch.patch_id},
        )

    def apply_patch(self, *, patch_id: str, context: ExecutionContext) -> PatchOperationResult:
        patch: Patch | None = None
        current_snapshot: FileSnapshot | None = None
        try:
            patch = self.patch_store.load(patch_id)
            self._emit(
                "patch.apply.started",
                context,
                {"patch_id": patch.patch_id, "relative_path": patch.relative_path},
            )
            if patch.snapshot_read_mode != SnapshotReadMode.FULL.value:
                return self._failure(
                    context=context,
                    operation="apply",
                    patch_id=patch.patch_id,
                    relative_path=patch.relative_path,
                    error_code="patch.partial_snapshot_denied",
                    reason="Cannot apply a patch created from a partial snapshot",
                    event_type="patch.apply.failed",
                    before_sha256=patch.before_sha256,
                    before_mtime_ns=patch.before_mtime_ns,
                )
            current_snapshot = FileSnapshot.capture(self.workspace_root, patch.relative_path)
            conflict = (
                current_snapshot.sha256 != patch.before_sha256
                or current_snapshot.mtime_ns != patch.before_mtime_ns
            )
            if conflict:
                return self._failure(
                    context=context,
                    operation="apply",
                    patch_id=patch.patch_id,
                    relative_path=patch.relative_path,
                    error_code="patch.conflict",
                    reason="Current file does not match patch base snapshot",
                    event_type="patch.apply.failed",
                    before_snapshot=current_snapshot,
                    before_sha256=patch.before_sha256,
                    before_mtime_ns=patch.before_mtime_ns,
                )
            self._atomic_write(Path(current_snapshot.absolute_path), patch.new_content)
            after_snapshot = FileSnapshot.capture(self.workspace_root, patch.relative_path)
            record = self._record(
                context=context,
                patch_id=patch.patch_id,
                relative_path=patch.relative_path,
                operation="apply",
                status="ok",
                before_sha256=current_snapshot.sha256,
                after_sha256=after_snapshot.sha256,
                before_mtime_ns=current_snapshot.mtime_ns,
                after_mtime_ns=after_snapshot.mtime_ns,
            )
            self._emit(
                "patch.applied",
                context,
                {
                    "patch_id": patch.patch_id,
                    "record_id": record.record_id,
                    "relative_path": patch.relative_path,
                },
            )
            self._emit_audit_recorded(context, record)
            return PatchOperationResult(
                ok=True,
                content={
                    "patch_id": patch.patch_id,
                    "record_id": record.record_id,
                    "relative_path": patch.relative_path,
                    "before_sha256": current_snapshot.sha256,
                    "after_sha256": after_snapshot.sha256,
                    "status": "applied",
                },
                metadata={"patch_id": patch.patch_id, "record_id": record.record_id},
            )
        except FileNotFoundError as exc:
            return self._failure(
                context=context,
                operation="apply",
                patch_id=patch_id,
                relative_path="",
                error_code="patch.not_found",
                reason=str(exc),
                event_type="patch.apply.failed",
            )
        except PatchError as exc:
            return self._failure(
                context=context,
                operation="apply",
                patch_id=patch.patch_id if patch is not None else patch_id,
                relative_path=patch.relative_path if patch is not None else "",
                error_code=exc.error_code,
                reason=str(exc),
                event_type="patch.apply.failed",
                before_snapshot=current_snapshot,
            )
        except Exception as exc:
            return self._failure(
                context=context,
                operation="apply",
                patch_id=patch.patch_id if patch is not None else patch_id,
                relative_path=patch.relative_path if patch is not None else "",
                error_code="patch.apply_failed",
                reason=str(exc),
                event_type="patch.apply.failed",
                before_snapshot=current_snapshot,
            )

    def rollback_patch(self, *, patch_id: str, context: ExecutionContext) -> PatchOperationResult:
        patch: Patch | None = None
        current_snapshot: FileSnapshot | None = None
        try:
            patch = self.patch_store.load(patch_id)
            self._emit(
                "patch.rollback.started",
                context,
                {"patch_id": patch.patch_id, "relative_path": patch.relative_path},
            )
            current_snapshot = FileSnapshot.capture(self.workspace_root, patch.relative_path)
            if current_snapshot.sha256 != patch.after_sha256:
                return self._failure(
                    context=context,
                    operation="rollback",
                    patch_id=patch.patch_id,
                    relative_path=patch.relative_path,
                    error_code="patch.conflict",
                    reason="Current file does not match patch after snapshot",
                    event_type="patch.rollback.failed",
                    before_snapshot=current_snapshot,
                )
            self._atomic_write(Path(current_snapshot.absolute_path), patch.original_content)
            after_snapshot = FileSnapshot.capture(self.workspace_root, patch.relative_path)
            record = self._record(
                context=context,
                patch_id=patch.patch_id,
                relative_path=patch.relative_path,
                operation="rollback",
                status="ok",
                before_sha256=current_snapshot.sha256,
                after_sha256=after_snapshot.sha256,
                before_mtime_ns=current_snapshot.mtime_ns,
                after_mtime_ns=after_snapshot.mtime_ns,
            )
            self._emit(
                "patch.rolled_back",
                context,
                {
                    "patch_id": patch.patch_id,
                    "record_id": record.record_id,
                    "relative_path": patch.relative_path,
                },
            )
            self._emit_audit_recorded(context, record)
            return PatchOperationResult(
                ok=True,
                content={
                    "patch_id": patch.patch_id,
                    "record_id": record.record_id,
                    "relative_path": patch.relative_path,
                    "status": "rolled_back",
                },
                metadata={"patch_id": patch.patch_id, "record_id": record.record_id},
            )
        except FileNotFoundError as exc:
            return self._failure(
                context=context,
                operation="rollback",
                patch_id=patch_id,
                relative_path="",
                error_code="patch.not_found",
                reason=str(exc),
                event_type="patch.rollback.failed",
            )
        except Exception as exc:
            return self._failure(
                context=context,
                operation="rollback",
                patch_id=patch.patch_id if patch is not None else patch_id,
                relative_path=patch.relative_path if patch is not None else "",
                error_code="patch.rollback_failed",
                reason=str(exc),
                event_type="patch.rollback.failed",
                before_snapshot=current_snapshot,
            )

    def _atomic_write(self, path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f".{path.name}.xcode-tmp")
        with temp_path.open("w", encoding="utf-8", newline="") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, path)

    def _failure(
        self,
        *,
        context: ExecutionContext,
        operation: str,
        patch_id: str | None,
        relative_path: str,
        error_code: str,
        reason: str,
        event_type: str,
        before_snapshot: FileSnapshot | None = None,
        before_sha256: str | None = None,
        before_mtime_ns: int | None = None,
    ) -> PatchOperationResult:
        record_id = None
        if operation in {"apply", "rollback"}:
            record = self._record(
                context=context,
                patch_id=patch_id or "",
                relative_path=relative_path,
                operation=operation,
                status="error",
                before_sha256=before_snapshot.sha256 if before_snapshot else before_sha256,
                after_sha256=None,
                before_mtime_ns=before_snapshot.mtime_ns if before_snapshot else before_mtime_ns,
                after_mtime_ns=None,
                error_code=error_code,
                reason=reason,
            )
            record_id = record.record_id
        payload = {
            "patch_id": patch_id,
            "relative_path": relative_path,
            "error_code": error_code,
            "reason": reason,
        }
        if record_id is not None:
            payload["record_id"] = record_id
        self._emit(event_type, context, payload)
        if operation in {"apply", "rollback"}:
            records = self.audit_store.read_all()
            if records:
                self._emit_audit_recorded(context, records[-1])
        metadata = {"error_code": error_code, "reason": error_code}
        if patch_id is not None:
            metadata["patch_id"] = patch_id
        if record_id is not None:
            metadata["record_id"] = record_id
        return PatchOperationResult(
            ok=False,
            content={"error": reason, "reason": error_code},
            metadata=metadata,
        )

    def _record(
        self,
        *,
        context: ExecutionContext,
        patch_id: str,
        relative_path: str,
        operation: str,
        status: str,
        before_sha256: str | None,
        after_sha256: str | None,
        before_mtime_ns: int | None,
        after_mtime_ns: int | None,
        error_code: str | None = None,
        reason: str | None = None,
    ) -> PatchRecord:
        record = PatchRecord.create(
            patch_id=patch_id,
            turn_id=context.turn_id,
            command_name=context.command_name,
            workspace_root=str(self.workspace_root),
            relative_path=relative_path,
            operation=operation,
            status=status,
            before_sha256=before_sha256,
            after_sha256=after_sha256,
            before_mtime_ns=before_mtime_ns,
            after_mtime_ns=after_mtime_ns,
            error_code=error_code,
            reason=reason,
            metadata=dict(context.metadata),
        )
        self.audit_store.append(record)
        return record

    def _emit_audit_recorded(self, context: ExecutionContext, record: PatchRecord) -> None:
        self._emit(
            "patch.audit.recorded",
            context,
            {
                "patch_id": record.patch_id,
                "record_id": record.record_id,
                "relative_path": record.relative_path,
                "operation": record.operation,
                "status": record.status,
                "error_code": record.error_code,
            },
        )

    def _emit(
        self,
        event_type: str,
        context: ExecutionContext,
        payload: dict[str, Any],
    ) -> None:
        if self.event_bus is None:
            return
        self.event_bus.emit(
            event_type,
            turn_id=context.turn_id,
            source="patch_transaction",
            payload=payload,
        )
