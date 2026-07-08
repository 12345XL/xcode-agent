from __future__ import annotations

from dataclasses import dataclass

from xcode_agent.policy.decision import Decision, PermissionDecision


@dataclass(frozen=True)
class HitlAdapter:
    """Human-in-the-loop adapter.

    Phase A is non-interactive by default: `ask` is treated as deny.
    Later UI layers can replace this adapter with terminal/TUI/Desktop approval.
    """

    default_for_ask: Decision = Decision.DENY

    def resolve(self, decision: PermissionDecision) -> PermissionDecision:
        if decision.decision != Decision.ASK:
            return decision
        return PermissionDecision(
            self.default_for_ask,
            f"ASK resolved as {self.default_for_ask}: {decision.reason}",
        )
