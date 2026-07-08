import sys

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.sandbox import LocalSandboxRunner, SandboxRunRequest, default_sandbox_profiles


class SandboxEchoCommand(Command):
    name = "sandbox.echo"
    description = "Sandbox echo test command."

    def execute(self, event_stream=None, execution_context=None, **kwargs):
        result = LocalSandboxRunner().run(
            SandboxRunRequest(
                command=[sys.executable, "-c", "print('sandbox')"],
                cwd=execution_context.cwd,
                profile=default_sandbox_profiles()["test_runner"],
            )
        )
        return CommandResult(ok=result.ok, content=result.__dict__, metadata={})


def test_sandbox_runner_can_be_used_below_session_runtime(tmp_path):
    registry = CommandRegistry()
    registry.register(SandboxEchoCommand())

    result = SessionRuntime(registry).run("sandbox.echo", workspace=tmp_path, cwd=tmp_path)

    assert result.ok is True
    assert "sandbox" in result.content["stdout"]

