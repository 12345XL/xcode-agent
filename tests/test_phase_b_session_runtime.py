import inspect
from pathlib import Path

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.policy.decision import RiskLevel


class EchoCommand(Command):
    name = "echo"
    description = "Echo a message."
    input_schema = {
        "type": "object",
        "properties": {"message": {"type": "string"}},
        "additionalProperties": False,
    }
    output_schema = {
        "type": "object",
        "properties": {"message": {"type": "string"}},
        "required": ["message"],
        "additionalProperties": False,
    }

    def execute(self, event_stream=None, message: str = "ok", **kwargs) -> CommandResult:
        return CommandResult(ok=True, content={"message": message}, metadata={"custom": "yes"})


class WorkspaceCommand(Command):
    name = "workspace.command"
    description = "Requires workspace."
    requires_workspace = True
    path_fields = ("path",)

    def execute(self, event_stream=None, **kwargs) -> CommandResult:
        return CommandResult(ok=True, content={"ok": True})


class PathInputCommand(Command):
    name = "path-input"
    description = "Accept a path-like Python value."
    input_schema = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
        "additionalProperties": False,
    }

    def execute(self, event_stream=None, path=None, **kwargs) -> CommandResult:
        return CommandResult(ok=True, content={"path": str(path)})


class FailingCommand(Command):
    name = "fail"
    description = "Fail at runtime."

    def execute(self, event_stream=None, **kwargs) -> CommandResult:
        raise RuntimeError("boom")


class InvalidOutputCommand(Command):
    name = "invalid"
    description = "Return invalid output."
    output_schema = EchoCommand.output_schema

    def execute(self, event_stream=None, **kwargs) -> CommandResult:
        return CommandResult(ok=True, content={"message": 123})


class HighRiskCommand(Command):
    name = "high-risk"
    description = "Requires approval."
    risk_level = RiskLevel.HIGH

    def execute(self, event_stream=None, **kwargs) -> CommandResult:
        return CommandResult(ok=True, content={"ok": True})


def runtime_for(*commands: Command) -> tuple[SessionRuntime, TestEventSink]:
    registry = CommandRegistry()
    for command in commands:
        registry.register(command)
    sink = TestEventSink()
    return SessionRuntime(registry, event_bus=EventBus([sink])), sink


def assert_one_turn(sink: TestEventSink, turn_id: str) -> None:
    assert sink.events
    assert all(event.turn_id == turn_id for event in sink.events)


def test_session_runtime_success_event_sequence_and_turn_id():
    runtime, sink = runtime_for(EchoCommand())

    result = runtime.run("echo", {"message": "hello"})

    assert result.ok is True
    assert result.content == {"message": "hello"}
    assert result.metadata["turn_id"].startswith("turn_")
    assert result.metadata["custom"] == "yes"
    assert sink.event_types() == [
        "session.started",
        "command.received",
        "command.resolved",
        "permission.requested",
        "permission.allowed",
        "tool.started",
        "validation.started",
        "validation.succeeded",
        "result.created",
        "tool.succeeded",
        "session.finished",
    ]
    assert_one_turn(sink, result.metadata["turn_id"])


def test_session_runtime_rejects_invalid_input_before_permission_and_execution():
    runtime, sink = runtime_for(EchoCommand())

    result = runtime.run("echo", {"message": 123})

    assert result.ok is False
    assert result.metadata["error_code"] == "validation.input_failed"
    assert result.content["error"] == "$.message must be string"
    assert sink.event_types() == [
        "session.started",
        "command.received",
        "command.resolved",
        "command.validation_failed",
        "result.created",
        "session.finished",
    ]


def test_session_runtime_accepts_python_path_for_string_schema(tmp_path):
    runtime, _sink = runtime_for(PathInputCommand())

    result = runtime.run("path-input", {"path": Path("README.md")}, workspace=tmp_path)

    assert result.ok is True
    assert result.content == {"path": "README.md"}


def test_session_runtime_permission_denied_for_missing_workspace():
    runtime, sink = runtime_for(WorkspaceCommand())

    result = runtime.run("workspace.command", {"path": "README.md"})

    assert result.ok is False
    assert result.metadata["error_code"] == "permission.denied"
    assert result.metadata["turn_id"].startswith("turn_")
    assert sink.event_types() == [
        "session.started",
        "command.received",
        "command.resolved",
        "permission.requested",
        "permission.denied",
        "result.created",
        "session.finished",
    ]
    assert_one_turn(sink, result.metadata["turn_id"])


def test_session_runtime_permission_denied_for_high_risk_command():
    runtime, sink = runtime_for(HighRiskCommand())

    result = runtime.run("high-risk")

    assert result.ok is False
    assert result.metadata["error_code"] == "permission.denied"
    assert "permission.denied" in sink.event_types()


def test_session_runtime_tool_failed_event_sequence_and_turn_id():
    runtime, sink = runtime_for(FailingCommand())

    result = runtime.run("fail")

    assert result.ok is False
    assert result.metadata["error_code"] == "tool.failed"
    assert result.metadata["turn_id"].startswith("turn_")
    assert sink.event_types() == [
        "session.started",
        "command.received",
        "command.resolved",
        "permission.requested",
        "permission.allowed",
        "tool.started",
        "tool.failed",
        "result.created",
        "session.finished",
    ]
    assert_one_turn(sink, result.metadata["turn_id"])


def test_session_runtime_validation_failed_event_sequence_and_turn_id():
    runtime, sink = runtime_for(InvalidOutputCommand())

    result = runtime.run("invalid")

    assert result.ok is False
    assert result.metadata["error_code"] == "validation.failed"
    assert result.metadata["turn_id"].startswith("turn_")
    assert sink.event_types() == [
        "session.started",
        "command.received",
        "command.resolved",
        "permission.requested",
        "permission.allowed",
        "tool.started",
        "validation.started",
        "validation.failed",
        "result.created",
        "session.finished",
    ]
    assert_one_turn(sink, result.metadata["turn_id"])


def test_session_runtime_command_not_found_event_sequence_and_turn_id():
    runtime, sink = runtime_for()

    result = runtime.run("missing")

    assert result.ok is False
    assert result.metadata["error_code"] == "command.not_found"
    assert result.metadata["turn_id"].startswith("turn_")
    assert sink.event_types() == [
        "session.started",
        "command.received",
        "command.not_found",
        "result.created",
        "session.finished",
    ]
    assert_one_turn(sink, result.metadata["turn_id"])


def test_command_registry_does_not_embed_phase_b_permission_logic():
    source = inspect.getsource(CommandRegistry)

    assert "PermissionPipeline" not in source
    assert "permission.denied" not in source
