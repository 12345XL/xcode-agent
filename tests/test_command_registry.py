import pytest

from xcode_agent.commands import default_command_registry
from xcode_agent.commands.doctor import DoctorCommand
from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.errors import CommandNotFoundError
from xcode_agent.core.event_stream import EventStream


def test_command_registry_registers_and_resolves_commands():
    registry = CommandRegistry()
    command = DoctorCommand()

    registry.register(command)

    assert registry.resolve("doctor") is command


def test_command_registry_rejects_duplicate_command():
    registry = CommandRegistry()
    registry.register(DoctorCommand())

    with pytest.raises(ValueError):
        registry.register(DoctorCommand())


def test_command_registry_rejects_missing_command():
    registry = CommandRegistry()

    with pytest.raises(CommandNotFoundError):
        registry.resolve("missing")


def test_command_registry_execute_emits_lifecycle_events(tmp_path):
    registry = default_command_registry()
    stream = EventStream(tmp_path / "events.jsonl")

    result = registry.execute("doctor", event_stream=stream)

    assert result.ok is True
    event_types = [event.event_type for event in stream.read_all()]
    assert "command.started" in event_types
    assert "command.finished" in event_types


def test_default_command_registry_registers_web_commands():
    names = {command.name for command in default_command_registry().list()}

    assert {"web.search", "web.fetch"}.issubset(names)


def test_tool_list_command_emits_tool_registered_events(tmp_path):
    registry = default_command_registry()
    stream = EventStream(tmp_path / "events.jsonl")

    result = registry.execute("tool.list", event_stream=stream)

    assert result.ok is True
    assert {tool["name"] for tool in result.content} >= {"FileRead", "FileSearch", "ContentSearch"}
    event_types = [event.event_type for event in stream.read_all()]
    assert event_types.count("tool.registered") == 3
