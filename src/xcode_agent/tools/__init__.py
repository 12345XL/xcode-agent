from xcode_agent.core.event_stream import EventStream
from xcode_agent.tools.content_search import ContentSearchTool
from xcode_agent.tools.file_read import FileReadTool
from xcode_agent.tools.file_search import FileSearchTool
from xcode_agent.tools.registry import ToolRegistry


def default_tool_registry(event_stream: EventStream | None = None) -> ToolRegistry:
    registry = ToolRegistry(event_stream=event_stream)
    registry.register(FileReadTool())
    registry.register(FileSearchTool())
    registry.register(ContentSearchTool())
    return registry
