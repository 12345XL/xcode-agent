from __future__ import annotations

from dataclasses import dataclass

from xcode_agent.approval.models import ApprovalRequest
from xcode_agent.platform.profiles import PolicyProfile

ALLOWED_COMMANDS = {"run.pytest", "run.ruff", "run.compileall", "git.diff", "patch.preview"}


@dataclass(frozen=True)
class ApprovalPolicyResult:
    status: str
    error_code: str | None = None
    approval_request: ApprovalRequest | None = None


class ApprovalPolicy:
    def __init__(self, profile: PolicyProfile | None = None) -> None:
        self.profile = profile or PolicyProfile.default()

    def evaluate(
        self,
        *,
        operation: str,
        command_name: str | None = None,
        risk_level: str = "low",
        patch_id: str | None = None,
        external_tool: bool = False,
        network: bool = False,
        destructive: bool = False,
    ) -> ApprovalPolicyResult:
        if destructive:
            return ApprovalPolicyResult("denied", error_code="approval.destructive_denied")
        if network and not self.profile.allow_network:
            return ApprovalPolicyResult("denied", error_code="approval.network_denied")
        if external_tool:
            if not self.profile.allow_external_tools:
                return self._pending(
                    operation,
                    risk_level,
                    command_name,
                    patch_id,
                    "External tool requires approval.",
                )
            return ApprovalPolicyResult("approved")
        if command_name in ALLOWED_COMMANDS:
            return ApprovalPolicyResult("approved")
        if command_name == "patch.apply":
            if self.profile.allow_patch_apply and not self.profile.require_patch_approval:
                return ApprovalPolicyResult("approved")
            return self._pending(
                operation,
                risk_level,
                command_name,
                patch_id,
                "patch.apply requires approval.",
            )
        if command_name == "patch.rollback":
            return ApprovalPolicyResult("approved")
        if risk_level in {"high", "critical"}:
            return self._pending(operation, risk_level, command_name, patch_id, "High risk.")
        return ApprovalPolicyResult("approved")

    def _pending(
        self,
        operation: str,
        risk_level: str,
        command_name: str | None,
        patch_id: str | None,
        reason: str,
    ) -> ApprovalPolicyResult:
        return ApprovalPolicyResult(
            "pending",
            error_code="approval.required",
            approval_request=ApprovalRequest.create(
                operation=operation,
                risk_level=risk_level,
                command_name=command_name,
                patch_id=patch_id,
                reason=reason,
            ),
        )

