from pathlib import Path

from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.workspace.workspace import Workspace


def create_patch(workspace: Path, *, initial: str = "value = 1\n", updated: str = "value = 2\n"):
    Workspace.init(workspace)
    target = workspace / "example.py"
    target.write_text(initial, encoding="utf-8")
    patch = SessionRuntime(default_command_registry()).run(
        "patch.create",
        {"path": "example.py", "content": updated},
        workspace=workspace,
        cwd=workspace,
    )
    assert patch.ok is True
    return target, patch.content["patch_id"]
