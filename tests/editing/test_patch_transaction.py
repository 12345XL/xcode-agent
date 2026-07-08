from __future__ import annotations

import os

from xcode_agent.core.execution_context import ExecutionContext, PermissionState
from xcode_agent.editing import PatchAuditStore, PatchStore, PatchTransaction
from xcode_agent.editing.diff_preview import build_unified_diff
from xcode_agent.editing.patch import Patch
from xcode_agent.editing.snapshot import FileSnapshot, SnapshotReadMode
from xcode_agent.events import EventBus, TestEventSink


def context_for(tmp_path, command_name="patch.create") -> ExecutionContext:
    return ExecutionContext(
        turn_id="turn_edit",
        session_id=None,
        command_name=command_name,
        workspace=tmp_path,
        cwd=tmp_path,
        user_input={},
        env={},
        permissions=PermissionState(),
        metadata={},
    )


def transaction_for(tmp_path) -> tuple[PatchTransaction, TestEventSink]:
    sink = TestEventSink()
    return PatchTransaction(workspace_root=tmp_path, event_bus=EventBus([sink])), sink


def test_create_patch_creates_diff_without_modifying_file(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("old\n", encoding="utf-8")
    transaction, sink = transaction_for(tmp_path)

    result = transaction.create_patch(
        path="README.md",
        new_content="new\n",
        context=context_for(tmp_path),
    )

    assert result.ok is True
    assert target.read_text(encoding="utf-8") == "old\n"
    assert result.content["status"] == "created"
    assert "--- a/README.md" in result.content["diff"]
    assert "+++ b/README.md" in result.content["diff"]
    assert "-old" in result.content["diff"]
    assert "+new" in result.content["diff"]
    assert sink.event_types() == [
        "patch.create.started",
        "patch.snapshot.created",
        "patch.diff.generated",
        "patch.created",
    ]


def test_diff_preview_is_deterministic():
    diff = build_unified_diff("README.md", "old\n", "new\n")

    assert diff == "--- a/README.md+++ b/README.md@@ -1 +1 @@-old\n+new\n"


def test_preview_diff_returns_stored_patch_diff(tmp_path):
    (tmp_path / "README.md").write_text("old\n", encoding="utf-8")
    transaction, _sink = transaction_for(tmp_path)
    created = transaction.create_patch(
        path="README.md",
        new_content="new\n",
        context=context_for(tmp_path),
    )

    preview = transaction.preview_diff(
        patch_id=str(created.content["patch_id"]),
        context=context_for(tmp_path, "patch.preview"),
    )

    assert preview.ok is True
    assert preview.content["diff"] == created.content["diff"]


def test_apply_patch_writes_when_hash_and_mtime_match(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("old\n", encoding="utf-8")
    transaction, sink = transaction_for(tmp_path)
    created = transaction.create_patch(
        path="README.md",
        new_content="new\n",
        context=context_for(tmp_path),
    )

    applied = transaction.apply_patch(
        patch_id=str(created.content["patch_id"]),
        context=context_for(tmp_path, "patch.apply"),
    )

    assert applied.ok is True
    assert target.read_text(encoding="utf-8") == "new\n"
    assert applied.metadata["patch_id"] == created.content["patch_id"]
    assert applied.metadata["record_id"].startswith("prec_")
    event_types = sink.event_types()
    assert event_types.index("patch.apply.started") < event_types.index("patch.applied")
    assert event_types.index("patch.applied") < event_types.index("patch.audit.recorded")


def test_apply_patch_rejects_hash_conflict_and_does_not_write(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("old\n", encoding="utf-8")
    transaction, _sink = transaction_for(tmp_path)
    created = transaction.create_patch(
        path="README.md",
        new_content="new\n",
        context=context_for(tmp_path),
    )
    target.write_text("manual\n", encoding="utf-8")

    applied = transaction.apply_patch(
        patch_id=str(created.content["patch_id"]),
        context=context_for(tmp_path, "patch.apply"),
    )

    assert applied.ok is False
    assert applied.metadata["error_code"] == "patch.conflict"
    assert target.read_text(encoding="utf-8") == "manual\n"


def test_apply_patch_rejects_mtime_conflict_and_does_not_write(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("old\n", encoding="utf-8")
    transaction, _sink = transaction_for(tmp_path)
    created = transaction.create_patch(
        path="README.md",
        new_content="new\n",
        context=context_for(tmp_path),
    )
    new_time = target.stat().st_mtime_ns + 1_000_000_000
    os.utime(target, ns=(new_time, new_time))

    applied = transaction.apply_patch(
        patch_id=str(created.content["patch_id"]),
        context=context_for(tmp_path, "patch.apply"),
    )

    assert applied.ok is False
    assert applied.metadata["error_code"] == "patch.conflict"
    assert target.read_text(encoding="utf-8") == "old\n"


def test_apply_patch_rejects_partial_snapshot(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("old\n", encoding="utf-8")
    partial = FileSnapshot.capture(
        tmp_path,
        "README.md",
        read_mode=SnapshotReadMode.PARTIAL,
        max_bytes=2,
    )
    patch = Patch.create(partial, "new\n").with_diff("partial")
    PatchStore(tmp_path).save(patch)
    transaction, _sink = transaction_for(tmp_path)

    applied = transaction.apply_patch(
        patch_id=patch.patch_id,
        context=context_for(tmp_path, "patch.apply"),
    )

    assert applied.ok is False
    assert applied.metadata["error_code"] == "patch.partial_snapshot_denied"
    assert target.read_text(encoding="utf-8") == "old\n"


def test_rollback_patch_restores_original_content_and_audits(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("old\n", encoding="utf-8")
    transaction, sink = transaction_for(tmp_path)
    created = transaction.create_patch(
        path="README.md",
        new_content="new\n",
        context=context_for(tmp_path),
    )
    applied = transaction.apply_patch(
        patch_id=str(created.content["patch_id"]),
        context=context_for(tmp_path, "patch.apply"),
    )

    rolled_back = transaction.rollback_patch(
        patch_id=str(created.content["patch_id"]),
        context=context_for(tmp_path, "patch.rollback"),
    )

    assert applied.ok is True
    assert rolled_back.ok is True
    assert target.read_text(encoding="utf-8") == "old\n"
    records = PatchAuditStore(tmp_path).read_all()
    assert [record.operation for record in records] == ["apply", "rollback"]
    assert records[-1].turn_id == "turn_edit"
    assert records[-1].patch_id == created.content["patch_id"]
    event_types = sink.event_types()
    assert "patch.rollback.started" in event_types
    assert "patch.rolled_back" in event_types
    assert "patch.audit.recorded" in event_types


def test_failed_apply_creates_failure_audit_record(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("old\n", encoding="utf-8")
    transaction, _sink = transaction_for(tmp_path)
    created = transaction.create_patch(
        path="README.md",
        new_content="new\n",
        context=context_for(tmp_path),
    )
    target.write_text("manual\n", encoding="utf-8")

    failed = transaction.apply_patch(
        patch_id=str(created.content["patch_id"]),
        context=context_for(tmp_path, "patch.apply"),
    )

    records = PatchAuditStore(tmp_path).read_all()
    assert failed.ok is False
    assert records[-1].operation == "apply"
    assert records[-1].status == "error"
    assert records[-1].error_code == "patch.conflict"
