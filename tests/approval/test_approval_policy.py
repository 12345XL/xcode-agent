from xcode_agent.approval import ApprovalPolicy


def test_approval_policy_allows_safe_validation_commands():
    result = ApprovalPolicy().evaluate(operation="run", command_name="run.pytest")

    assert result.status == "approved"


def test_approval_policy_requires_patch_apply_approval():
    result = ApprovalPolicy().evaluate(
        operation="patch.apply",
        command_name="patch.apply",
        patch_id="patch_1",
    )

    assert result.status == "pending"
    assert result.error_code == "approval.required"
    assert result.approval_request is not None


def test_approval_policy_denies_destructive_operations():
    result = ApprovalPolicy().evaluate(operation="delete", destructive=True)

    assert result.status == "denied"
    assert result.error_code == "approval.destructive_denied"

