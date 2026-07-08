class XcodeAgentError(Exception):
    """Base error for Xcode Agent."""


class WorkspaceError(XcodeAgentError):
    """Workspace-related failure."""


class PathSecurityError(WorkspaceError):
    """Path escapes workspace or violates path policy."""


class ToolError(XcodeAgentError):
    """Tool definition or execution failure."""


class ToolNotFoundError(ToolError):
    """Tool is not registered."""


class ToolPermissionError(ToolError):
    """Tool call was denied by policy."""


class ToolValidationError(ToolError):
    """Tool input failed validation."""


class CommandError(XcodeAgentError):
    """Command definition or execution failure."""


class CommandNotFoundError(CommandError):
    """Command is not registered."""
