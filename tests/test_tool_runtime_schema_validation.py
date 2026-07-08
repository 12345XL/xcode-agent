from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.tools.base import Tool, ToolContext, ToolMetadata
from xcode_agent.tools.registry import ToolRegistry
from xcode_agent.tools.runtime import ToolRuntime


class EchoTool(Tool):
    metadata = ToolMetadata(
        name="Echo",
        description="Echo a message.",
        input_schema={
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
            "additionalProperties": False,
        },
        output_schema={"type": "string"},
        risk_level=RiskLevel.LOW,
        requires_workspace=False,
    )

    def call(self, arguments, context: ToolContext) -> ToolResult:
        return ToolResult(name=self.name, ok=True, content=arguments["message"])


def runtime_for(tmp_path):
    registry = ToolRegistry()
    registry.register(EchoTool())
    stream = EventStream(tmp_path / "events.jsonl")
    return ToolRuntime(registry, event_stream=stream), stream


def test_schema_validation_rejects_missing_required_field(tmp_path):
    runtime, stream = runtime_for(tmp_path)

    result = runtime.run("Echo", {})

    assert result.ok is False
    assert result.metadata["reason"] == "validation_failed"
    assert result.metadata["error_code"] == "validation.failed"
    assert "tool.validation_failed" in [event.event_type for event in stream.read_all()]


def test_schema_validation_rejects_wrong_type(tmp_path):
    runtime, _stream = runtime_for(tmp_path)

    result = runtime.run("Echo", {"message": 123})

    assert result.ok is False
    assert result.metadata["reason"] == "validation_failed"
    assert result.metadata["error_code"] == "validation.failed"


def test_schema_validation_rejects_unknown_fields_when_disallowed(tmp_path):
    runtime, _stream = runtime_for(tmp_path)

    result = runtime.run("Echo", {"message": "ok", "extra": True})

    assert result.ok is False
    assert result.metadata["reason"] == "validation_failed"
    assert result.metadata["error_code"] == "validation.failed"
