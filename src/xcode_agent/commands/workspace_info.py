from __future__ import annotations

from pathlib import Path

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.core.event_stream import EventStream
from xcode_agent.storage.config_store import ConfigStore
from xcode_agent.workspace.workspace import Workspace


class WorkspaceInfoCommand(Command):
    name = "workspace.info"
    description = "Show workspace information."
    requires_workspace = True
    input_schema = {
        "type": "object",
        "properties": {"root": {"type": "string"}},
        "additionalProperties": False,
    }

    def execute(
        self,
        event_stream: EventStream | None = None,
        root: str | Path = ".",
        **kwargs,
    ) -> CommandResult:
        ws = Workspace.load(root)
        ConfigStore(ws.layout.config_path).read_text(event_stream=event_stream)
        return CommandResult(
            ok=True,
            content=ws.info(),
            metadata={"state_exists": ws.layout.state_dir.exists()},
        )
