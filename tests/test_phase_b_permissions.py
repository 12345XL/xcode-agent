import pytest

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.core.execution_context import ExecutionContext, PermissionState
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.permissions.pipeline import PermissionPipeline
from xcode_agent.permissions.workspace_scope import WorkspaceScopeError, WorkspaceScopeResolver


class PathCommand(Command):
    name = "path.command"
    description = "Checks user paths."
    requires_workspace = True
    path_fields = ("path",)

    def execute(self, event_stream=None, **kwargs) -> CommandResult:
        return CommandResult(ok=True, content={})


def context_for(tmp_path, **user_input) -> ExecutionContext:
    return ExecutionContext(
        turn_id="turn_test",
        session_id=None,
        command_name="path.command",
        workspace=tmp_path,
        cwd=tmp_path,
        user_input=user_input,
        env={},
        permissions=PermissionState(),
        metadata={},
    )


def test_workspace_scope_resolves_inside_workspace(tmp_path):
    resolver = WorkspaceScopeResolver()
    child = tmp_path / "src" / "main.py"

    resolved = resolver.resolve_path(tmp_path, "src/main.py")

    assert resolved == child.resolve()


def test_workspace_scope_rejects_missing_workspace():
    resolver = WorkspaceScopeResolver()

    with pytest.raises(WorkspaceScopeError):
        resolver.resolve_workspace(None)


def test_workspace_scope_rejects_parent_traversal(tmp_path):
    resolver = WorkspaceScopeResolver()

    with pytest.raises(WorkspaceScopeError):
        resolver.resolve_path(tmp_path, "../outside.txt")


def test_workspace_scope_rejects_absolute_path_outside_workspace(tmp_path):
    resolver = WorkspaceScopeResolver()
    outside = tmp_path.parent / "outside.txt"

    with pytest.raises(WorkspaceScopeError):
        resolver.resolve_path(tmp_path, outside)


def test_workspace_scope_accepts_cwd_inside_workspace(tmp_path):
    resolver = WorkspaceScopeResolver()
    child = tmp_path / "src"
    child.mkdir()

    assert resolver.resolve_cwd(tmp_path, child) == child.resolve()


def test_workspace_scope_rejects_cwd_outside_workspace(tmp_path):
    resolver = WorkspaceScopeResolver()

    with pytest.raises(WorkspaceScopeError):
        resolver.resolve_cwd(tmp_path, tmp_path.parent)


def test_permission_pipeline_emits_allowed_for_safe_command(tmp_path):
    sink = TestEventSink()
    pipeline = PermissionPipeline(event_bus=EventBus([sink]))

    decision = pipeline.check(PathCommand(), context_for(tmp_path, path="README.md"))

    assert decision.allowed is True
    assert sink.event_types() == ["permission.requested", "permission.allowed"]


def test_permission_pipeline_denies_path_escape(tmp_path):
    sink = TestEventSink()
    pipeline = PermissionPipeline(event_bus=EventBus([sink]))

    decision = pipeline.check(PathCommand(), context_for(tmp_path, path="../outside.txt"))

    assert decision.allowed is False
    assert decision.error_code == "permission.denied"
    assert sink.event_types() == ["permission.requested", "permission.denied"]
