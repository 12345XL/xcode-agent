from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from xcode_agent.policy.decision import Decision, PermissionDecision, RiskLevel


class ToolLike(Protocol):
    name: str
    risk_level: RiskLevel
    is_read_only: bool
    is_destructive: bool


@dataclass(frozen=True)
class PermissionPolicy:
    """Default Phase A permission policy."""

    read_only_default_allow: bool = True

    def decide(self, tool: ToolLike) -> PermissionDecision:
        if tool.is_destructive:
            return PermissionDecision(Decision.DENY, "Destructive tools are denied in Phase A")
        if tool.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}:
            return PermissionDecision(
                Decision.ASK,
                f"High-risk tool requires approval: {tool.name}",
            )
        if tool.is_read_only and self.read_only_default_allow:
            return PermissionDecision(Decision.ALLOW, "Read-only tool is allowed")
        return PermissionDecision(Decision.ASK, f"Tool requires approval: {tool.name}")
