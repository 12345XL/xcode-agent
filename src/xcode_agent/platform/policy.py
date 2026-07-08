from __future__ import annotations

from dataclasses import dataclass

from xcode_agent.platform.profiles import PolicyProfile


@dataclass(frozen=True)
class PlatformPolicy:
    profile: PolicyProfile

    def external_tools_allowed(self) -> bool:
        return self.profile.allow_external_tools

    def patch_apply_requires_approval(self) -> bool:
        return self.profile.require_patch_approval and not self.profile.allow_patch_apply

    def network_allowed(self) -> bool:
        return self.profile.allow_network

