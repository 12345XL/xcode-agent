from __future__ import annotations

CHECKPOINT_REQUIRED_KEYS = {"checkpoint_id", "run_id", "task_id", "step_index", "status"}
APPROVAL_REQUEST_KEYS = {"approval_id", "operation", "risk_level", "created_at"}
APPROVAL_DECISION_KEYS = {"approval_id", "decision", "decided_at"}
PATCH_AUDIT_KEYS = {"record_id", "patch_id", "operation", "status", "timestamp"}
RUN_STATE_KEYS = {"run_id", "status", "workspace_root"}
