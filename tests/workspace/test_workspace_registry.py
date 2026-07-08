from xcode_agent.workspace.records import WorkspaceRecord
from xcode_agent.workspace.registry import WorkspaceRegistry


def test_workspace_registry_registers_lists_and_gets(tmp_path):
    registry = WorkspaceRegistry(tmp_path / "workspaces.json")
    root = tmp_path / "project"
    root.mkdir()
    record = registry.register(WorkspaceRecord.create(root, name="project"))

    assert registry.get(record.workspace_id) == record
    assert registry.list()[0].name == "project"


def test_workspace_registry_replaces_same_root(tmp_path):
    registry = WorkspaceRegistry(tmp_path / "workspaces.json")
    root = tmp_path / "project"
    root.mkdir()

    registry.register(WorkspaceRecord.create(root, name="one"))
    registry.register(WorkspaceRecord.create(root, name="two"))

    assert len(registry.list()) == 1
    assert registry.list()[0].name == "two"

