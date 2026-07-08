from xcode_agent.commands.dev import (
    GitDiffCommand,
    RunCompileallCommand,
    RunPytestCommand,
    RunRuffCommand,
)
from xcode_agent.commands.doctor import DoctorCommand
from xcode_agent.commands.init import InitCommand
from xcode_agent.commands.patch import (
    ApplyPatchCommand,
    CreatePatchCommand,
    DiffPreviewCommand,
    RollbackPatchCommand,
)
from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.commands.tool_list import ToolListCommand
from xcode_agent.commands.workspace_info import WorkspaceInfoCommand
from xcode_agent.config import ProductConfigLoader
from xcode_agent.external_tools.mcp_lifecycle import MCPManager


def default_command_registry() -> CommandRegistry:
    from xcode_agent.web.commands import WebFetchCommand, WebSearchCommand

    registry = CommandRegistry()
    registry.register(DoctorCommand())
    registry.register(InitCommand())
    registry.register(WorkspaceInfoCommand())
    registry.register(ToolListCommand())
    registry.register(CreatePatchCommand())
    registry.register(DiffPreviewCommand())
    registry.register(ApplyPatchCommand())
    registry.register(RollbackPatchCommand())
    registry.register(GitDiffCommand())
    registry.register(RunCompileallCommand())
    registry.register(RunPytestCommand())
    registry.register(RunRuffCommand())
    registry.register(WebSearchCommand())
    registry.register(WebFetchCommand())
    return registry


def build_command_registry(
    root=".",
    *,
    include_mcp: bool = True,
    mcp_manager: MCPManager | None = None,
) -> CommandRegistry:
    registry = default_command_registry()
    if not include_mcp:
        return registry
    manager = mcp_manager
    if manager is None:
        platform_config = ProductConfigLoader(root).load_platform_config()
        manager = MCPManager(root, platform_config, persistent=False)
    for command in manager.build_commands():
        try:
            registry.register(command)
        except ValueError:
            continue
    return registry
