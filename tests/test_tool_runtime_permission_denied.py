from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.runtime_types import ToolCall, ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.tools import default_tool_registry
from xcode_agent.tools.base import Tool, ToolContext, ToolMetadata
from xcode_agent.tools.registry import ToolRegistry
from xcode_agent.tools.runtime import ToolRuntime


class HighRiskTool(Tool):
    metadata = ToolMetadata(
        name="HighRisk",
        description="Needs approval.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        risk_level=RiskLevel.HIGH,
        is_read_only=False,
        requires_workspace=False,
    )

    def call(self, arguments, context: ToolContext) -> ToolResult:
        return ToolResult(name=self.name, ok=True, content="should not run")


def test_tool_runtime_returns_failure_when_permission_denied(tmp_path):
    registry = ToolRegistry()
    registry.register(HighRiskTool())
    stream = EventStream(tmp_path / "events.jsonl")
    runtime = ToolRuntime(registry, event_stream=stream)

    result = runtime.run(
        ToolCall(
            name="HighRisk",
            arguments={},
            tool_call_id="toolcall_denied",
            turn_id="turn_denied",
        )
    )

    assert result.ok is False
    assert result.metadata["reason"] == "permission_denied"
    assert result.metadata["error_code"] == "permission.denied"
    assert result.metadata["tool_call_id"] == "toolcall_denied"
    assert result.metadata["turn_id"] == "turn_denied"
    event_types = [event.event_type for event in stream.read_all()]
    assert "permission.decided" in event_types
    assert "permission.denied" in event_types


def test_missing_workspace_emits_permission_denied(tmp_path):
    stream = EventStream(tmp_path / "events.jsonl")
    runtime = ToolRuntime(default_tool_registry(), event_stream=stream)

    result = runtime.run(
        ToolCall(
            name="FileRead",
            arguments={"path": "README.md"},
            tool_call_id="toolcall_workspace",
            turn_id="turn_workspace",
        )
    )

    assert result.ok is False
    assert result.metadata["reason"] == "permission_denied"
    assert result.metadata["error_code"] == "permission.denied"
    assert result.metadata["turn_id"] == "turn_workspace"
    events = stream.read_all()
    assert "permission.denied" in [event.event_type for event in events]
    assert "tool.failed" not in [event.event_type for event in events]
