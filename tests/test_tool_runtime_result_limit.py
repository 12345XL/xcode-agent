from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.tools.base import Tool, ToolContext, ToolMetadata
from xcode_agent.tools.registry import ToolRegistry
from xcode_agent.tools.runtime import ToolRuntime


class LargeResultTool(Tool):
    metadata = ToolMetadata(
        name="LargeResult",
        description="Return a large string.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        output_schema={"type": "string"},
        risk_level=RiskLevel.LOW,
        requires_workspace=False,
        result_size_limit=5,
    )

    def call(self, arguments, context: ToolContext) -> ToolResult:
        return ToolResult(name=self.name, ok=True, content="abcdefghij")


def test_tool_runtime_truncates_large_result(tmp_path):
    registry = ToolRegistry()
    registry.register(LargeResultTool())
    stream = EventStream(tmp_path / "events.jsonl")
    runtime = ToolRuntime(registry, event_stream=stream)

    result = runtime.run("LargeResult", {})

    assert result.ok is True
    assert result.content == "abcde"
    assert result.metadata["truncated"] is True
    assert result.metadata["original_size_chars"] == 10
    assert "tool.result_truncated" in [event.event_type for event in stream.read_all()]
