from xcode_agent.approval import ApprovalPolicy
from xcode_agent.platform import PolicyProfile


def test_patch_apply_can_be_permitted_by_profile():
    profile = PolicyProfile(
        name="permit_patch",
        allow_patch_apply=True,
        require_patch_approval=False,
    )

    result = ApprovalPolicy(profile).evaluate(
        operation="patch.apply",
        command_name="patch.apply",
    )

    assert result.status == "approved"

