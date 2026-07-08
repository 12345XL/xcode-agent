from __future__ import annotations

import os

from xcode_agent.editing.snapshot import FileSnapshot, SnapshotReadMode


def test_file_snapshot_captures_full_metadata_and_sha256(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("hello\n", encoding="utf-8")

    snapshot = FileSnapshot.capture(tmp_path, "README.md")

    assert snapshot.workspace_root == str(tmp_path.resolve())
    assert snapshot.relative_path == "README.md"
    assert snapshot.absolute_path == str(target.resolve())
    assert snapshot.exists is True
    assert snapshot.size_bytes == target.stat().st_size
    assert snapshot.mtime_ns == target.stat().st_mtime_ns
    assert snapshot.content == "hello\n"
    assert snapshot.read_mode == "full"
    assert len(snapshot.sha256) == 64


def test_file_snapshot_detects_hash_changes(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("hello\n", encoding="utf-8")
    snapshot = FileSnapshot.capture(tmp_path, "README.md")

    target.write_text("changed\n", encoding="utf-8")

    assert snapshot.has_changed() is True


def test_file_snapshot_detects_mtime_changes(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("hello\n", encoding="utf-8")
    snapshot = FileSnapshot.capture(tmp_path, "README.md")

    new_time = (target.stat().st_mtime_ns + 1_000_000_000)
    os.utime(target, ns=(new_time, new_time))

    assert snapshot.has_changed() is True


def test_partial_snapshot_marks_read_mode_and_truncates_content(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("abcdefghij", encoding="utf-8")

    snapshot = FileSnapshot.capture(
        tmp_path,
        "README.md",
        read_mode=SnapshotReadMode.PARTIAL,
        max_bytes=4,
    )

    assert snapshot.read_mode == "partial"
    assert snapshot.content == "abcd"
    assert snapshot.is_full() is False
