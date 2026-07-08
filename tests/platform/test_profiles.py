from xcode_agent.platform import (
    PlatformPolicy,
    default_policy_profiles,
    default_sandbox_profiles,
)


def test_default_profiles_are_safe():
    policies = default_policy_profiles()
    sandboxes = default_sandbox_profiles()

    assert policies["default"].allow_external_tools is False
    assert policies["default"].require_patch_approval is True
    assert sandboxes["local_restricted"].allow_network is False
    assert sandboxes["read_only"].allow_write is False


def test_platform_policy_helpers():
    policy = PlatformPolicy(default_policy_profiles()["default"])

    assert policy.external_tools_allowed() is False
    assert policy.patch_apply_requires_approval() is True
    assert policy.network_allowed() is False

