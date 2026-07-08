from __future__ import annotations

from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.events.event_bus import EventBus
from xcode_agent.permissions.broker import PermissionBroker
from xcode_agent.permissions.decision import PermissionDecision
from xcode_agent.permissions.rules import CommandLike, PermissionRules


class PermissionPipeline:
    def __init__(
        self,
        *,
        rules: PermissionRules | None = None,
        broker: PermissionBroker | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self.rules = rules or PermissionRules()
        self.broker = broker or PermissionBroker()
        self.event_bus = event_bus

    def check(self, command: CommandLike, context: ExecutionContext) -> PermissionDecision:
        self._emit(
            "permission.requested",
            context,
            {
                "command": command.name,
                "requires_workspace": command.requires_workspace,
            },
        )
        decision = self.broker.resolve(self.rules.evaluate(command, context))
        if decision.allowed:
            self._emit("permission.allowed", context, {"command": command.name})
        else:
            self._emit(
                "permission.denied",
                context,
                {
                    "command": command.name,
                    "reason": decision.reason,
                    "error_code": decision.error_code,
                },
            )
        return decision

    def _emit(
        self,
        event_type: str,
        context: ExecutionContext,
        payload: dict[str, object],
    ) -> None:
        if self.event_bus is None:
            return
        self.event_bus.emit(
            event_type,
            turn_id=context.turn_id,
            source="permission.pipeline",
            payload=payload,
        )
