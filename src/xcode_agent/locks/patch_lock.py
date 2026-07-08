from xcode_agent.locks.lock_store import LockStore

PATCH_APPLY_LOCK = "patch.apply.lock"
APPROVAL_DECISION_LOCK = "approval.decision.lock"

__all__ = ["APPROVAL_DECISION_LOCK", "PATCH_APPLY_LOCK", "LockStore"]
