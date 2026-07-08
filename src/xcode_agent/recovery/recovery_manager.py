from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from xcode_agent.agent.checkpoint import CheckpointStore
from xcode_agent.approval.workflow import approval_store_for, build_patch_review
from xcode_agent.config.product import ProductConfigLoader
from xcode_agent.llm.runtime import resolve_llm
from xcode_agent.recovery.errors import RecoveryError
from xcode_agent.recovery.run_state import RunStateStore
from xcode_agent.reports.redaction import redact_value
from xcode_agent.workspace.workspace import Workspace


class RecoveryManager:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.workspace = Workspace.load(self.root)
        self.recovery_dir = self.workspace.layout.state_dir / "recovery"
        self.events_path = self.recovery_dir / "events.jsonl"

    def abandon(self, run_id: str, *, reason: str | None = None) -> dict[str, Any]:
        state = RunStateStore(self.root).mark_abandoned(run_id, reason=reason)
        self._write_event(
            "recovery.run.abandoned",
            run_id,
            {"reason": reason, "status": state.status},
        )
        return {"ok": True, "run": state.to_dict()}

    def resume(self, run_id: str) -> dict[str, Any]:
        store = RunStateStore(self.root)
        state = store.require(run_id)
        if state.status == "abandoned":
            raise RecoveryError(
                "Abandoned runs cannot be resumed.",
                error_code="recovery.abandoned",
            )
        if state.status not in {"interrupted", "resumable"}:
            raise RecoveryError(
                f"Run is not resumable from status {state.status}.",
                error_code="recovery.not_resumable",
            )
        checkpoint = CheckpointStore(self.root).load_latest(run_id)
        if checkpoint is None:
            raise RecoveryError(
                "Cannot resume without a checkpoint.",
                error_code="recovery.no_checkpoint",
            )

        pending_patch_ids = list(state.pending_patch_ids or checkpoint.open_patch_ids)
        pending_approvals = self._pending_approvals(pending_patch_ids)
        stale_patches = self._stale_patches(pending_patch_ids)
        resume_check = {
            "last_checkpoint": checkpoint.to_dict(),
            "pending_patch_ids": pending_patch_ids,
            "pending_approvals": pending_approvals,
            "stale_patches": stale_patches,
            "workspace_snapshot_status": "conflict" if stale_patches else "ok",
        }
        if stale_patches:
            self._write_event("recovery.run.resume_blocked", run_id, resume_check)
            return {
                "ok": False,
                "resumed": False,
                "metadata": {"error_code": "recovery.stale_patch"},
                "content": redact_value(resume_check),
            }

        from xcode_agent.agent.runtime import AgentRuntime

        saved_profile = state.model_profile
        if saved_profile == "fake" or ProductConfigLoader(self.root).get_model_profile(
            saved_profile or ""
        ) is None:
            saved_profile = None
        resolved = resolve_llm(self.root, profile_name=saved_profile)
        result = AgentRuntime(
            llm_client=resolved.client,
            max_steps=1,
            model=resolved.profile.model,
            model_profile=resolved.profile.name,
        ).run(
            f"Resume interrupted run {run_id}: {state.task or 'No task text available.'}",
            workspace=self.root,
            cwd=self.root,
        )
        self._write_event(
            "recovery.run.resumed",
            run_id,
            {"resumed_run_id": result.run_id, "status": result.status, **resume_check},
        )
        return {
            "ok": True,
            "resumed": True,
            "content": {
                "original_run_id": run_id,
                "resumed_run_id": result.run_id,
                "resume_check": redact_value(resume_check),
                "result": result.to_dict(),
            },
            "metadata": {},
        }

    def _pending_approvals(self, patch_ids: list[str]) -> list[dict[str, Any]]:
        store = approval_store_for(self.root)
        decisions = {decision.approval_id: decision for decision in store.list_decisions()}
        approvals = []
        for request in store.list_requests():
            decision = decisions.get(request.approval_id)
            if request.patch_id not in patch_ids or decision is not None:
                continue
            approvals.append(
                {
                    "approval_id": request.approval_id,
                    "patch_id": request.patch_id,
                    "operation": request.operation,
                    "status": "pending",
                }
            )
        return approvals

    def _stale_patches(self, patch_ids: list[str]) -> list[dict[str, Any]]:
        stale = []
        for patch_id in patch_ids:
            try:
                review = build_patch_review(self.root, patch_id)
            except Exception as exc:
                stale.append(
                    {
                        "patch_id": patch_id,
                        "status": "stale",
                        "reason": str(exc),
                    }
                )
                continue
            snapshot = review.get("snapshot", {})
            if snapshot.get("conflict_risk") != "none":
                stale.append(
                    {
                        "patch_id": patch_id,
                        "status": "conflict",
                        "reason": snapshot.get("conflict_risk"),
                    }
                )
        return stale

    def _write_event(self, event_type: str, run_id: str, payload: dict[str, Any]) -> None:
        self.recovery_dir.mkdir(parents=True, exist_ok=True)
        event = {
            "event_type": event_type,
            "run_id": run_id,
            "timestamp": datetime.now(UTC).isoformat(),
            "payload": redact_value(payload),
        }
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
