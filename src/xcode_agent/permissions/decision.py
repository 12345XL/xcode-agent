from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    reason: str
    error_code: str | None = None

    @classmethod
    def allow(cls, reason: str = "allowed") -> PermissionDecision:
        return cls(allowed=True, reason=reason)

    @classmethod
    def deny(
        cls,
        reason: str,
        error_code: str = "permission.denied",
    ) -> PermissionDecision:
        return cls(allowed=False, reason=reason, error_code=error_code)
