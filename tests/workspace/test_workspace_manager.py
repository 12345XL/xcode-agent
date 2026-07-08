import pytest

from xcode_agent.workspace.errors import WorkspaceManagerError
from xcode_agent.workspace.manager import WorkspaceManager
from xcode_agent.workspace.records import WorkspaceRecord


def test_workspace_manager_register_inspect_and_cleanup_dry_run(tmp_path):
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    manager = WorkspaceManager.for_root(registry_root)

    record = manager.register(project)
    inspected = manager.inspect(record.workspace_id)
    cleanup = manager.cleanup(record.workspace_id)

    assert inspected["workspace_id"] == record.workspace_id
    assert inspected["health"]["state_exists"] is True
    assert cleanup["dry_run"] is True
    assert all(".xcode" in target for target in cleanup["targets"])


def test_workspace_cleanup_rejects_state_path_escape(tmp_path):
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    manager = WorkspaceManager.for_root(registry_root)
    record = WorkspaceRecord.create(project)
    escaped = WorkspaceRecord(
        workspace_id=record.workspace_id,
        root=record.root,
        name=record.name,
        registered_at=record.registered_at,
        last_seen_at=record.last_seen_at,
        state_path=tmp_path / "outside-state",
        metadata=record.metadata,
    )
    manager.registry.register(escaped)

    with pytest.raises(WorkspaceManagerError) as exc:
        manager.cleanup(record.workspace_id, dry_run=False)

    assert exc.value.error_code == "workspace.cleanup_forbidden"


def test_workspace_cleanup_dry_run_does_not_modify_state(tmp_path):
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    manager = WorkspaceManager.for_root(registry_root)
    project = tmp_path / "project"
    project.mkdir()
    record = manager.register(project)
    trace_dir = project / ".xcode" / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)
    trace_file = trace_dir / "trace.jsonl"
    trace_file.write_text("event\n", encoding="utf-8")

    cleanup = manager.cleanup(record.workspace_id, dry_run=True)

    assert cleanup["dry_run"] is True
    assert trace_file.exists()


def test_workspace_cleanup_does_not_delete_source_files(tmp_path):
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    manager = WorkspaceManager.for_root(registry_root)
    project = tmp_path / "project"
    project.mkdir()
    source_file = project / "source.py"
    source_file.write_text("value = 1\n", encoding="utf-8")
    record = manager.register(project)
    trace_dir = project / ".xcode" / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)
    trace_file = trace_dir / "trace.jsonl"
    trace_file.write_text("event\n", encoding="utf-8")

    cleanup = manager.cleanup(record.workspace_id, dry_run=False)

    assert cleanup["dry_run"] is False
    assert source_file.read_text(encoding="utf-8") == "value = 1\n"
    assert not trace_file.exists()
