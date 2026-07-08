from xcode_agent.approval import ApprovalDecision, ApprovalRequest, ApprovalStore


def test_approval_store_persists_requests_and_decisions(tmp_path):
    store = ApprovalStore(tmp_path / ".xcode" / "approval")
    request = ApprovalRequest.create(operation="patch.apply", risk_level="high")
    decision = ApprovalDecision.create(request.approval_id, "approved")

    store.save_request(request)
    store.save_decision(decision)

    assert store.list_requests()[0].approval_id == request.approval_id
    assert store.get_decision(request.approval_id).decision == "approved"

