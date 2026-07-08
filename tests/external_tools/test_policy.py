from xcode_agent.external_tools import ExternalToolPolicy


def test_external_tool_policy_is_disabled_by_default():
    policy = ExternalToolPolicy()

    assert policy.allows("external.echo") is False
    assert policy.require_approval is True


def test_external_tool_policy_allows_configured_tool():
    policy = ExternalToolPolicy(allow_external_tools=True, allowed_tools=["external.echo"])

    assert policy.allows("external.echo") is True

