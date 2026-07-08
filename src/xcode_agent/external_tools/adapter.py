from __future__ import annotations

from typing import Any, Protocol

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.events.event_bus import EventBus
from xcode_agent.external_tools.manifest import ExternalToolManifest
from xcode_agent.external_tools.policy import ExternalToolPolicy


class ExternalToolAdapter(Protocol):
    manifest: ExternalToolManifest

    def invoke(self, payload: dict[str, Any]) -> CommandResult:
        raise NotImplementedError


class ExternalToolCommand(Command):
    def __init__(
        self,
        adapter: ExternalToolAdapter,
        *,
        policy: ExternalToolPolicy | None = None,
    ) -> None:
        self.adapter = adapter
        self.policy = policy or ExternalToolPolicy()
        self.name = adapter.manifest.command_name
        self.description = adapter.manifest.description
        self.input_schema = adapter.manifest.input_schema
        self.output_schema = adapter.manifest.output_schema

    def execute(
        self,
        event_stream: EventStream | None = None,
        execution_context: ExecutionContext | None = None,
        event_bus: EventBus | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        if self.policy.require_approval and not self.policy.allows(self.name):
            return CommandResult(
                ok=False,
                content={"error": "External tool requires approval."},
                metadata={"error_code": "external_tool.approval_required"},
            )
        return self.adapter.invoke(kwargs)


class EchoExternalToolAdapter:
    def __init__(self, manifest: ExternalToolManifest) -> None:
        self.manifest = manifest

    def invoke(self, payload: dict[str, Any]) -> CommandResult:
        return CommandResult(ok=True, content={"payload": payload}, metadata={})
