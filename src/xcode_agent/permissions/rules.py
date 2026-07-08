from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.permissions.decision import PermissionDecision
from xcode_agent.permissions.workspace_scope import WorkspaceScopeError, WorkspaceScopeResolver
from xcode_agent.policy.decision import RiskLevel


class CommandLike(Protocol):
    name: str
    requires_workspace: bool
    risk_level: RiskLevel
    is_destructive: bool
    path_fields: tuple[str, ...]


class PermissionRules:
    def __init__(self, scope_resolver: WorkspaceScopeResolver | None = None) -> None:
        self.scope_resolver = scope_resolver or WorkspaceScopeResolver()

    def evaluate(self, command: CommandLike, context: ExecutionContext) -> PermissionDecision:
        if getattr(command, "is_destructive", False):
            return PermissionDecision.deny(f"Destructive command is denied: {command.name}")

        if getattr(command, "risk_level", RiskLevel.LOW) in {RiskLevel.HIGH, RiskLevel.CRITICAL}:
            return PermissionDecision.deny(f"High-risk command requires approval: {command.name}")

        try:
            path_fields = tuple(self._path_fields(command, context.user_input))
            if command.requires_workspace or path_fields or context.workspace is not None:
                self.scope_resolver.resolve_cwd(context.workspace, context.cwd)
            for field in path_fields:
                for value in self._path_values(context.user_input[field]):
                    self.scope_resolver.resolve_path(context.workspace, value, context.cwd)
        except WorkspaceScopeError as exc:
            return PermissionDecision.deny(exc.reason, exc.error_code)

        return PermissionDecision.allow("Command is allowed")

    def _path_fields(self, command: CommandLike, user_input: dict[str, Any]) -> Iterable[str]:
        explicit = getattr(command, "path_fields", ())
        if explicit:
            return [field for field in explicit if field in user_input]
        return [
            field
            for field in user_input
            if field in {"path", "paths"} or field.endswith("_path")
        ]

    def _path_values(self, value: Any) -> Iterable[Any]:
        if isinstance(value, list | tuple):
            return value
        return [value]
