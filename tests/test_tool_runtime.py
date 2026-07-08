from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.runtime_types import ToolCall, ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.storage.trace_store import TraceStore
from xcode_agent.tools import default_tool_registry
from xcode_agent.tools.base import Tool, ToolContext, ToolMetadata
from xcode_agent.tools.registry import ToolRegistry
from xcode_agent.tools.runtime import ToolRuntime
from xcode_agent.workspace.workspace import Workspace


class FailingTool(Tool):
    metadata = ToolMetadata(
        name="Failing",
        description="Raises at runtime.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        risk_level=RiskLevel.LOW,
        requires_workspace=False,
    )

    def call(self, arguments, context: ToolContext) -> ToolResult:
        raise RuntimeError("boom")


def test_tool_runtime_runs_file_read(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    ws = Workspace.init(tmp_path)
    stream = TraceStore(ws.layout.traces_dir).open_stream()
    runtime = ToolRuntime(
        default_tool_registry(),
        event_stream=stream,
        context=ToolContext(workspace=ws),
    )

    result = runtime.run(ToolCall(name="FileRead", arguments={"path": "README.md"}))

    assert result.ok is True
    assert result.content == "hello"
    event_types = [event.event_type for event in stream.read_all()]
    assert "tool.started" in event_types
    assert "permission.decided" in event_types
    assert "tool.finished" in event_types


def test_tool_runtime_failure_preserves_reason_and_adds_dotted_error_code(tmp_path):
    registry = ToolRegistry()
    registry.register(FailingTool())
    stream = EventStream(tmp_path / "events.jsonl")
    runtime = ToolRuntime(registry, event_stream=stream)

    result = runtime.run("Failing", {})

    assert result.ok is False
    assert result.metadata["reason"] == "tool_failed"
    assert result.metadata["error_code"] == "tool.failed"
    event = [event for event in stream.read_all() if event.event_type == "tool.failed"][0]
    assert event.payload["reason"] == "tool_failed"
    assert event.payload["error_code"] == "tool.failed"
