from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.external_tools import (
    EchoExternalToolAdapter,
    ExternalToolCommand,
    ExternalToolManifest,
    ExternalToolPolicy,
)


def test_external_tool_command_requires_approval_by_default(tmp_path):
    manifest = ExternalToolManifest.create(
        name="echo",
        command_name="external.echo",
        description="Echo tool",
    )
    registry = CommandRegistry()
    registry.register(ExternalToolCommand(EchoExternalToolAdapter(manifest)))

    result = SessionRuntime(registry).run("external.echo", {"value": 1}, workspace=tmp_path)

    assert result.ok is False
    assert result.metadata["error_code"] == "external_tool.approval_required"


def test_external_tool_command_runs_through_session_runtime_when_allowed(tmp_path):
    manifest = ExternalToolManifest.create(
        name="echo",
        command_name="external.echo",
        description="Echo tool",
    )
    policy = ExternalToolPolicy(
        allow_external_tools=True,
        allowed_tools=["external.echo"],
        require_approval=True,
    )
    registry = CommandRegistry()
    registry.register(ExternalToolCommand(EchoExternalToolAdapter(manifest), policy=policy))

    result = SessionRuntime(registry).run("external.echo", {"value": 1}, workspace=tmp_path)

    assert result.ok is True
    assert result.content["payload"]["value"] == 1

