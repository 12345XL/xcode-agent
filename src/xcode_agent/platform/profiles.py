from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any


@dataclass(frozen=True)
class PolicyProfile:
    name: str
    allow_patch_apply: bool = False
    require_patch_approval: bool = True
    allow_external_tools: bool = False
    allow_network: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def default(cls) -> PolicyProfile:
        return cls(name="default")

    def with_overrides(self, **kwargs: Any) -> PolicyProfile:
        return replace(self, **{key: value for key, value in kwargs.items() if value is not None})


@dataclass(frozen=True)
class SandboxProfile:
    name: str
    mode: str = "local_restricted"
    allow_write: bool = False
    allow_network: bool = False
    max_processes: int | None = 1
    timeout_seconds: int | None = 30
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def default(cls) -> SandboxProfile:
        return cls(name="local_restricted")


def default_policy_profiles() -> dict[str, PolicyProfile]:
    return {
        "default": PolicyProfile.default(),
        "permissive_patch": PolicyProfile(
            name="permissive_patch",
            allow_patch_apply=True,
            require_patch_approval=False,
        ),
        "offline_external_review": PolicyProfile(
            name="offline_external_review",
            allow_external_tools=True,
            allow_network=False,
        ),
    }


def default_sandbox_profiles() -> dict[str, SandboxProfile]:
    return {
        "local_restricted": SandboxProfile.default(),
        "read_only": SandboxProfile(name="read_only", mode="read_only"),
        "no_network": SandboxProfile(name="no_network", mode="local_restricted"),
        "test_runner": SandboxProfile(
            name="test_runner",
            mode="test_runner",
            allow_write=False,
            allow_network=False,
            timeout_seconds=180,
        ),
        "patch_apply_allowed": SandboxProfile(
            name="patch_apply_allowed",
            mode="patch_apply_allowed",
            allow_write=True,
            allow_network=False,
            timeout_seconds=60,
        ),
    }

