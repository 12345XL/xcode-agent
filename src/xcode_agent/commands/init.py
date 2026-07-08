from __future__ import annotations

from pathlib import Path

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.config import ProductInitializer
from xcode_agent.core.event_stream import EventStream
from xcode_agent.storage.config_store import ConfigStore
from xcode_agent.storage.trace_store import TraceStore
from xcode_agent.workspace.workspace import Workspace


class InitCommand(Command):
    name = "init"
    description = "Initialize .xcode workspace state directory."
    requires_workspace = True
    input_schema = {
        "type": "object",
        "properties": {
            "root": {"type": "string"},
            "force": {"type": "boolean"},
        },
        "additionalProperties": False,
    }

    def execute(
        self,
        event_stream: EventStream | None = None,
        root: str | Path = ".",
        force: bool = False,
        **kwargs,
    ) -> CommandResult:
        root_path = Path(root).resolve()
        ws = Workspace.load(root_path)
        ws.layout.ensure()
        stream = event_stream or TraceStore(ws.layout.traces_dir).open_stream()
        stream.emit(
            "workspace.initialized",
            {"root": str(ws.root), "state_dir": str(ws.layout.state_dir)},
        )
        ConfigStore(ws.layout.config_path).read_text(event_stream=stream)
        product_init = ProductInitializer(root_path).initialize(force=force)
        content = {
            **ws.info(),
            "product_init": product_init.to_dict(),
            "next_steps": product_init.next_steps,
        }
        return CommandResult(ok=True, content=content, metadata={"trace": str(stream.path)})
