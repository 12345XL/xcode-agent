import time

from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.tools.base import Tool, ToolContext, ToolMetadata
from xcode_agent.tools.registry import ToolRegistry
from xcode_agent.tools.runtime import ToolRuntime


class SleepTool(Tool):
    metadata = ToolMetadata(
        name="Sleep",
        description="Sleep past timeout.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        risk_level=RiskLevel.LOW,
        requires_workspace=False,
        timeout_seconds=0.01,
    )

    def call(self, arguments, context: ToolContext) -> ToolResult:
        time.sleep(0.1)
        return ToolResult(name=self.name, ok=True, content="done")


def test_tool_runtime_returns_failure_on_timeout(tmp_path):
    registry = ToolRegistry()
    registry.register(SleepTool())
    stream = EventStream(tmp_path / "events.jsonl")
    runtime = ToolRuntime(registry, event_stream=stream)

    result = runtime.run("Sleep", {})

    assert result.ok is False
    assert result.metadata["reason"] == "timeout"
    timeout_events = [event for event in stream.read_all() if event.event_type == "tool.timeout"]
    assert timeout_events
    assert timeout_events[0].payload["reason"] == "timeout"
