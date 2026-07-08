import pytest

from xcode_agent.core.errors import ToolNotFoundError
from xcode_agent.tools import default_tool_registry
from xcode_agent.tools.file_read import FileReadTool
from xcode_agent.tools.registry import ToolRegistry


def test_default_tools_registered():
    registry = default_tool_registry()
    names = {tool.name for tool in registry.list()}
    assert {"FileRead", "FileSearch", "ContentSearch"}.issubset(names)


def test_duplicate_tool_registration_rejected():
    registry = ToolRegistry()
    registry.register(FileReadTool())
    with pytest.raises(ValueError):
        registry.register(FileReadTool())


def test_missing_tool_rejected():
    registry = ToolRegistry()
    with pytest.raises(ToolNotFoundError):
        registry.resolve("Nope")
