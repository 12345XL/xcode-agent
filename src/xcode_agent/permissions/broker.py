from __future__ import annotations

from xcode_agent.permissions.decision import PermissionDecision


class PermissionBroker:
    def resolve(self, decision: PermissionDecision) -> PermissionDecision:
        return decision
