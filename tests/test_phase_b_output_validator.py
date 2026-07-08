from xcode_agent.core.execution_context import ExecutionContext, PermissionState
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.validation.output_validator import OutputValidator


def context() -> ExecutionContext:
    return ExecutionContext(
        turn_id="turn_validation",
        session_id=None,
        command_name="validate",
        workspace=None,
        cwd=None,
        user_input={},
        env={},
        permissions=PermissionState(),
        metadata={"status": "ignored", "turn_id": "ignored"},
    )


def test_output_validator_validates_content_only():
    sink = TestEventSink()
    validator = OutputValidator(event_bus=EventBus([sink]))
    schema = {
        "type": "object",
        "properties": {"message": {"type": "string"}},
        "required": ["message"],
        "additionalProperties": False,
    }

    result = validator.validate(
        content={"message": "ok"},
        output_schema=schema,
        context=context(),
        name="validate",
    )

    assert result.ok is True
    assert sink.event_types() == ["validation.started", "validation.succeeded"]


def test_output_validator_returns_validation_failed_for_invalid_content():
    sink = TestEventSink()
    validator = OutputValidator(event_bus=EventBus([sink]))

    result = validator.validate(
        content={"message": 123},
        output_schema={"type": "object", "properties": {"message": {"type": "string"}}},
        context=context(),
        name="validate",
    )

    assert result.ok is False
    assert result.error_code == "validation.failed"
    assert sink.event_types() == ["validation.started", "validation.failed"]
