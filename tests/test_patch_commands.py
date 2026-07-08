from __future__ import annotations

import json

from xcode_agent.cli import main
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus, TestEventSink


def test_patch_commands_round_trip_through_session_runtime(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("old\n", encoding="utf-8")
    sink = TestEventSink()
    runtime = SessionRuntime(default_command_registry(), event_bus=EventBus([sink]))

    created = runtime.run(
        "patch.create",
        {"path": "README.md", "content": "new\n"},
        workspace=tmp_path,
        cwd=tmp_path,
    )
    preview = runtime.run(
        "patch.preview",
        {"patch_id": created.content["patch_id"]},
        workspace=tmp_path,
        cwd=tmp_path,
    )
    applied = runtime.run(
        "patch.apply",
        {"patch_id": created.content["patch_id"]},
        workspace=tmp_path,
        cwd=tmp_path,
    )
    rolled_back = runtime.run(
        "patch.rollback",
        {"patch_id": created.content["patch_id"]},
        workspace=tmp_path,
        cwd=tmp_path,
    )

    assert created.ok is True
    assert preview.ok is True
    assert applied.ok is True
    assert rolled_back.ok is True
    assert target.read_text(encoding="utf-8") == "old\n"
    assert created.metadata["turn_id"].startswith("turn_")
    assert applied.metadata["record_id"].startswith("prec_")
    assert rolled_back.metadata["record_id"].startswith("prec_")
    assert "patch.create.started" in sink.event_types()
    assert "patch.audit.recorded" in sink.event_types()


def test_patch_command_path_escape_is_permission_denied(tmp_path):
    runtime = SessionRuntime(default_command_registry())

    result = runtime.run(
        "patch.create",
        {"path": "../outside.txt", "content": "new"},
        workspace=tmp_path,
        cwd=tmp_path,
    )

    assert result.ok is False
    assert result.metadata["error_code"] == "permission.denied"


def test_patch_cli_create_preview_apply_rollback_smoke(tmp_path, capsys):
    target = tmp_path / "README.md"
    content_file = tmp_path / "new.txt"
    target.write_text("old\n", encoding="utf-8")
    content_file.write_text("new\n", encoding="utf-8")

    main(
        [
            "patch",
            "--root",
            str(tmp_path),
            "create",
            "README.md",
            "--content-file",
            str(content_file),
        ]
    )
    created = json.loads(capsys.readouterr().out)
    patch_id = created["content"]["patch_id"]

    main(["patch", "--root", str(tmp_path), "preview", patch_id])
    preview = json.loads(capsys.readouterr().out)

    main(["patch", "--root", str(tmp_path), "apply", patch_id])
    applied = json.loads(capsys.readouterr().out)

    main(["patch", "--root", str(tmp_path), "rollback", patch_id])
    rolled_back = json.loads(capsys.readouterr().out)

    assert created["ok"] is True
    assert preview["ok"] is True
    assert applied["ok"] is True
    assert rolled_back["ok"] is True
    assert target.read_text(encoding="utf-8") == "old\n"
