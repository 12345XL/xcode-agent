from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from xcode_agent.approval.errors import ApprovalError
from xcode_agent.approval.models import ApprovalDecision, ApprovalRequest
from xcode_agent.approval.policy import ApprovalPolicy
from xcode_agent.approval.store import ApprovalStore
from xcode_agent.commands import default_command_registry
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.editing.audit import PatchAuditStore
from xcode_agent.editing.patch import PatchStore
from xcode_agent.editing.snapshot import FileSnapshot
from xcode_agent.locks import LockError, LockStore
from xcode_agent.locks.patch_lock import APPROVAL_DECISION_LOCK


def approval_store_for(root: str | Path) -> ApprovalStore:
    return ApprovalStore(Path(root).resolve() / ".xcode" / "approval")


def list_approvals(root: str | Path, *, include_all: bool = False) -> dict[str, Any]:
    store = approval_store_for(root)
    decisions = {decision.approval_id: decision for decision in store.list_decisions()}
    requests = sorted(store.list_requests(), key=lambda request: request.created_at.isoformat())
    items = []
    for request in requests:
        decision = decisions.get(request.approval_id)
        status = decision.decision if decision is not None else "pending"
        if status != "pending" and not include_all:
            continue
        items.append(_request_summary(request, decision))
    return {"approvals": items}


def show_approval(root: str | Path, approval_id: str) -> dict[str, Any]:
    store = approval_store_for(root)
    request = store.get_request(approval_id)
    if request is None:
        raise ApprovalError(
            f"Approval request not found: {approval_id}",
            error_code="approval.not_found",
        )
    decision = store.get_decision(approval_id)
    content: dict[str, Any] = {"approval": _request_summary(request, decision)}
    if request.patch_id:
        try:
            review = build_patch_review(root, request.patch_id)
            preview = _run_patch_command(root, "patch.preview", {"patch_id": request.patch_id})
            if preview.ok:
                review["diff"] = preview.content["diff"]
            content["patch_review"] = review
        except ApprovalError as exc:
            content["patch_review"] = {
                "ok": False,
                "metadata": {"error_code": exc.error_code, "error": str(exc)},
            }
    return content


def review_patch(root: str | Path, patch_id: str) -> dict[str, Any]:
    preview = _run_patch_command(root, "patch.preview", {"patch_id": patch_id})
    if not preview.ok:
        return {
            "ok": False,
            "content": preview.content,
            "metadata": preview.metadata,
        }
    review = build_patch_review(root, patch_id)
    request = ensure_patch_approval_request(root, patch_id)
    return {
        "ok": True,
        "content": {
            **review,
            "diff": preview.content["diff"],
            "approval": _request_summary(
                request,
                approval_store_for(root).get_decision(request.approval_id),
            ),
        },
        "metadata": {"approval_id": request.approval_id, "patch_id": patch_id},
    }


def approve_request(
    root: str | Path,
    approval_id: str,
    *,
    reason: str | None = None,
    apply: bool = False,
) -> dict[str, Any]:
    store = approval_store_for(root)
    request = _require_request(store, approval_id)
    existing = store.get_decision(approval_id)
    if existing is not None and existing.decision == "denied":
        return _approval_failure(
            "approval.already_denied",
            {
                "approval": _request_summary(request, existing),
                "applied": False,
            },
        )
    if existing is None:
        try:
            with LockStore(root).hold(
                APPROVAL_DECISION_LOCK,
                owner_run_id=approval_id,
                metadata={"approval_id": approval_id, "decision": "approved"},
            ):
                decision = store.save_decision(
                    ApprovalDecision.create(
                        approval_id,
                        "approved",
                        reason=reason,
                        metadata={"patch_id": request.patch_id},
                    )
                )
        except LockError as exc:
            return _approval_failure(
                exc.error_code,
                {"approval": _request_summary(request, existing), "applied": False},
            )
    else:
        decision = existing

    if not apply:
        return {
            "ok": True,
            "content": {
                "approval": _request_summary(request, decision),
                "already_decided": existing is not None,
                "applied": False,
                "tool_result": None,
            },
            "metadata": {"approval_id": approval_id},
        }

    if request.patch_id is None:
        return _approval_failure(
            "approval.missing_patch_id",
            {"approval": _request_summary(request, decision), "applied": False},
        )
    if patch_already_applied(root, request.patch_id):
        return {
            "ok": True,
            "content": {
                "approval": _request_summary(request, decision),
                "already_decided": existing is not None,
                "applied": True,
                "already_applied": True,
                "tool_result": None,
            },
            "metadata": {"approval_id": approval_id, "patch_id": request.patch_id},
        }

    tool_result = _run_patch_command(
        root,
        "patch.apply",
        {"patch_id": request.patch_id},
        metadata={
            "approval_id": approval_id,
            "approval_decision": "approved",
            "approved_by": "approval_cli",
        },
    )
    if not tool_result.ok:
        return {
            "ok": False,
            "content": {
                "approval": _request_summary(request, decision),
                "applied": False,
                "tool_result": _tool_result_dict(tool_result),
            },
            "metadata": tool_result.metadata,
        }
    return {
        "ok": True,
        "content": {
            "approval": _request_summary(request, decision),
            "already_decided": existing is not None,
            "applied": True,
            "already_applied": False,
            "tool_result": _tool_result_dict(tool_result),
        },
        "metadata": {"approval_id": approval_id, "patch_id": request.patch_id},
    }


def deny_request(
    root: str | Path,
    approval_id: str,
    *,
    reason: str | None = None,
) -> dict[str, Any]:
    store = approval_store_for(root)
    request = _require_request(store, approval_id)
    existing = store.get_decision(approval_id)
    if existing is not None and existing.decision == "approved":
        return _approval_failure(
            "approval.already_approved",
            {"approval": _request_summary(request, existing)},
        )
    if existing is None:
        try:
            with LockStore(root).hold(
                APPROVAL_DECISION_LOCK,
                owner_run_id=approval_id,
                metadata={"approval_id": approval_id, "decision": "denied"},
            ):
                decision = store.save_decision(
                    ApprovalDecision.create(
                        approval_id,
                        "denied",
                        reason=reason,
                        metadata={"patch_id": request.patch_id},
                    )
                )
        except LockError as exc:
            return _approval_failure(
                exc.error_code,
                {"approval": _request_summary(request, existing)},
            )
        already_decided = False
    else:
        decision = existing
        already_decided = True
    return {
        "ok": True,
        "content": {
            "approval": _request_summary(request, decision),
            "already_decided": already_decided,
        },
        "metadata": {"approval_id": approval_id},
    }


def ensure_patch_approval_request(root: str | Path, patch_id: str) -> ApprovalRequest:
    store = approval_store_for(root)
    existing = _find_patch_request(store, patch_id)
    if existing is not None:
        return existing
    policy_result = ApprovalPolicy().evaluate(
        operation="patch.apply",
        command_name="patch.apply",
        risk_level="high",
        patch_id=patch_id,
    )
    if policy_result.status == "denied":
        raise ApprovalError(
            "Patch approval was denied by policy.",
            error_code=policy_result.error_code or "approval.denied",
        )
    request = policy_result.approval_request
    if request is None:
        request = ApprovalRequest.create(
            operation="patch.apply",
            risk_level="high",
            command_name="patch.apply",
            patch_id=patch_id,
            reason="patch.apply requires approval.",
        )
    return store.save_request(request)


def build_patch_review(root: str | Path, patch_id: str) -> dict[str, Any]:
    root_path = Path(root).resolve()
    try:
        patch = PatchStore(root_path).load(patch_id)
    except FileNotFoundError as exc:
        raise ApprovalError(str(exc), error_code="patch.not_found") from exc
    current = FileSnapshot.capture(root_path, patch.relative_path)
    base_matches = (
        current.sha256 == patch.before_sha256 and current.mtime_ns == patch.before_mtime_ns
    )
    return {
        "patch_id": patch.patch_id,
        "affected_files": [patch.relative_path],
        "relative_path": patch.relative_path,
        "risk": {
            "risk_level": "high",
            "approval_required": True,
            "reason": "patch.apply modifies workspace files.",
        },
        "snapshot": {
            "base_matches_current": base_matches,
            "conflict_risk": "none" if base_matches else "base_changed",
            "before_sha256": patch.before_sha256,
            "current_sha256": current.sha256,
            "before_mtime_ns": patch.before_mtime_ns,
            "current_mtime_ns": current.mtime_ns,
        },
    }


def patch_already_applied(root: str | Path, patch_id: str) -> bool:
    return any(
        record.patch_id == patch_id and record.operation == "apply" and record.status == "ok"
        for record in PatchAuditStore(root).read_all()
    )


def _require_request(store: ApprovalStore, approval_id: str) -> ApprovalRequest:
    request = store.get_request(approval_id)
    if request is None:
        raise ApprovalError(
            f"Approval request not found: {approval_id}",
            error_code="approval.not_found",
        )
    return request


def _find_patch_request(store: ApprovalStore, patch_id: str) -> ApprovalRequest | None:
    for request in store.list_requests():
        if request.patch_id == patch_id and request.operation == "patch.apply":
            return request
    return None


def _request_summary(
    request: ApprovalRequest,
    decision: ApprovalDecision | None = None,
) -> dict[str, Any]:
    return {
        "approval_id": request.approval_id,
        "operation": request.operation,
        "risk_level": request.risk_level,
        "command_name": request.command_name,
        "patch_id": request.patch_id,
        "status": decision.decision if decision is not None else "pending",
        "reason": decision.reason if decision is not None else request.reason,
        "created_at": request.created_at.isoformat(),
        "decided_at": decision.decided_at.isoformat() if decision is not None else None,
        "metadata": request.metadata,
    }


def _run_patch_command(
    root: str | Path,
    command_name: Literal["patch.preview", "patch.apply"],
    user_input: dict[str, Any],
    *,
    metadata: dict[str, Any] | None = None,
) -> ToolResult:
    root_path = Path(root).resolve()
    return SessionRuntime(default_command_registry()).run(
        command_name,
        user_input,
        workspace=root_path,
        cwd=root_path,
        metadata=metadata,
    )


def _tool_result_dict(result: ToolResult) -> dict[str, Any]:
    return {
        "ok": result.ok,
        "command_name": result.name,
        "content": result.content,
        "metadata": result.metadata,
    }


def _approval_failure(error_code: str, content: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": False,
        "content": content,
        "metadata": {"error_code": error_code},
    }
