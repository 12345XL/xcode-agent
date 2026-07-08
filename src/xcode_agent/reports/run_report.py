from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from xcode_agent.approval.workflow import approval_store_for
from xcode_agent.editing.audit import PatchAuditStore
from xcode_agent.recovery import RunState, RunStateStore
from xcode_agent.reports.redaction import redact_value
from xcode_agent.workspace.workspace import Workspace


@dataclass(frozen=True)
class RunReport:
    run_id: str
    task: str | None
    status: str
    started_at: str | None
    ended_at: str | None
    duration_ms: int | None
    model_profile: str | None
    plan_summary: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    patches: list[dict[str, Any]] = field(default_factory=list)
    approvals: list[dict[str, Any]] = field(default_factory=list)
    files_changed: list[str] = field(default_factory=list)
    tests_run: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    trace_refs: list[str] = field(default_factory=list)
    checkpoint_refs: list[str] = field(default_factory=list)
    audit_refs: list[str] = field(default_factory=list)
    secret_redaction_status: str = "redacted"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return redact_value(asdict(self))


class RunReportBuilder:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.workspace = Workspace.load(self.root)
        self.layout = self.workspace.layout
        self.run_store = RunStateStore(self.root)

    def list_runs(self, *, status: str | None = None) -> list[dict[str, Any]]:
        states = self.run_store.list(status=status)
        seen = {state.run_id for state in states}
        states.extend(
            state
            for state in self._checkpoint_run_states()
            if state.run_id not in seen and (status is None or state.status == status)
        )
        return [redact_value(state.to_dict()) for state in sorted(states, key=_state_sort_key)]

    def status(self, run_id: str) -> dict[str, Any]:
        state = self._load_state(run_id)
        latest_checkpoint = self._latest_checkpoint(run_id)
        pending_patch_ids = _list_str(latest_checkpoint.get("open_patch_ids", []))
        content = state.to_dict()
        if latest_checkpoint:
            content["last_checkpoint"] = latest_checkpoint
            content["last_completed_step"] = latest_checkpoint.get("step_index")
            content["pending_patch_ids"] = pending_patch_ids
            content["resumable"] = state.status == "interrupted"
            content["resumable_reason"] = (
                "interrupted run can be resumed"
                if state.status == "interrupted"
                else state.resumable_reason
            )
        content["pending_approvals"] = self._pending_approvals(pending_patch_ids)
        return redact_value(content)

    def build(self, run_id: str) -> RunReport:
        state = self._load_state(run_id)
        checkpoints = self._checkpoint_dicts(run_id)
        trace_matches = self._trace_matches(run_id)
        patch_records = self._patch_records(run_id, checkpoints)
        approvals = self._approval_records(patch_records)
        errors = self._errors(state, trace_matches)
        trace_refs = [str(item["path"]) for item in trace_matches]
        checkpoint_refs = [str(item["_path"]) for item in checkpoints if item.get("_path")]
        audit_refs = self._audit_refs()
        started_at = state.started_at or _first_timestamp(trace_matches)
        ended_at = state.ended_at or _terminal_timestamp(trace_matches)
        report = RunReport(
            run_id=run_id,
            task=state.task,
            status=state.status,
            started_at=started_at,
            ended_at=ended_at,
            duration_ms=_duration_ms(started_at, ended_at),
            model_profile=state.model_profile,
            plan_summary=self._plan_summary(trace_matches),
            tool_calls=self._tool_calls(trace_matches),
            patches=patch_records,
            approvals=approvals,
            files_changed=sorted(
                {
                    str(record.get("relative_path"))
                    for record in patch_records
                    if record.get("relative_path")
                }
            ),
            tests_run=self._tests_run(),
            errors=errors,
            trace_refs=trace_refs,
            checkpoint_refs=checkpoint_refs,
            audit_refs=audit_refs,
            metadata={
                **state.metadata,
                "workspace_root": str(self.root),
                "checkpoint_count": len(checkpoints),
                "trace_event_count": sum(len(item["events"]) for item in trace_matches),
            },
        )
        return RunReport(**redact_value(report.to_dict()))

    def _load_state(self, run_id: str) -> RunState:
        state = self.run_store.get(run_id)
        if state is not None:
            return state
        checkpoint = self._latest_checkpoint(run_id)
        if checkpoint:
            return RunState(
                run_id=run_id,
                task_id=checkpoint.get("task_id"),
                task=None,
                status=str(checkpoint.get("status", "unknown")),
                workspace_root=str(self.root),
                step_count=int(checkpoint.get("step_index", 0)),
                latest_checkpoint_path=checkpoint.get("_path"),
                pending_patch_ids=_list_str(checkpoint.get("open_patch_ids", [])),
                metadata={"source": "checkpoint"},
            )
        return RunState(
            run_id=run_id,
            task_id=None,
            task=None,
            status="unknown",
            workspace_root=str(self.root),
            metadata={"missing_state": True},
        )

    def _checkpoint_run_states(self) -> list[RunState]:
        if not self.layout.checkpoints_dir.exists():
            return []
        states = []
        for run_dir in sorted(self.layout.checkpoints_dir.iterdir()):
            if not run_dir.is_dir():
                continue
            latest = self._latest_checkpoint(run_dir.name)
            if not latest:
                continue
            states.append(
                RunState(
                    run_id=run_dir.name,
                    task_id=latest.get("task_id"),
                    task=None,
                    status=str(latest.get("status", "unknown")),
                    workspace_root=str(self.root),
                    step_count=int(latest.get("step_index", 0)),
                    latest_checkpoint_path=latest.get("_path"),
                    pending_patch_ids=_list_str(latest.get("open_patch_ids", [])),
                    metadata={"source": "checkpoint"},
                )
            )
        return states

    def _checkpoint_dicts(self, run_id: str) -> list[dict[str, Any]]:
        run_dir = self.layout.checkpoints_dir / run_id
        if not run_dir.exists():
            return []
        checkpoints = []
        for path in sorted(run_dir.glob("checkpoint-*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                checkpoints.append(
                    {
                        "_path": str(path),
                        "status": "corrupted",
                        "error_code": "checkpoint.corrupted",
                    }
                )
                continue
            if isinstance(data, dict):
                data["_path"] = str(path)
                checkpoints.append(data)
        return checkpoints

    def _latest_checkpoint(self, run_id: str) -> dict[str, Any]:
        checkpoints = self._checkpoint_dicts(run_id)
        return checkpoints[-1] if checkpoints else {}

    def _trace_matches(self, run_id: str) -> list[dict[str, Any]]:
        if not self.layout.traces_dir.exists():
            return []
        matches = []
        for path in sorted(self.layout.traces_dir.glob("*.jsonl")):
            events = []
            for line in _read_lines(path):
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if _event_matches_run(event, run_id):
                    events.append(event)
            if events:
                matches.append({"trace_id": path.stem, "path": str(path), "events": events})
        return matches

    def _patch_records(
        self,
        run_id: str,
        checkpoints: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        try:
            records = [record.to_dict() for record in PatchAuditStore(self.root).read_all()]
        except Exception:
            return []
        checkpoint_patch_ids = {
            patch_id
            for checkpoint in checkpoints
            for patch_id in _list_str(checkpoint.get("open_patch_ids", []))
        }
        matched = [
            record
            for record in records
            if record.get("metadata", {}).get("agent_run_id") == run_id
            or record.get("patch_id") in checkpoint_patch_ids
        ]
        return redact_value(matched or records)

    def _approval_records(self, patch_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        patch_ids = {
            str(record.get("patch_id"))
            for record in patch_records
            if record.get("patch_id")
        }
        try:
            store = approval_store_for(self.root)
            decisions = {decision.approval_id: decision for decision in store.list_decisions()}
            approvals = []
            for request in store.list_requests():
                decision = decisions.get(request.approval_id)
                if patch_ids and request.patch_id not in patch_ids:
                    continue
                approvals.append(
                    {
                        "approval_id": request.approval_id,
                        "operation": request.operation,
                        "command_name": request.command_name,
                        "patch_id": request.patch_id,
                        "status": decision.decision if decision else "pending",
                        "reason": decision.reason if decision else request.reason,
                        "created_at": request.created_at.isoformat(),
                        "decided_at": decision.decided_at.isoformat() if decision else None,
                        "metadata": request.metadata,
                    }
                )
        except Exception:
            return []
        return redact_value(approvals)

    def _pending_approvals(self, patch_ids: list[str]) -> list[dict[str, Any]]:
        approvals = self._approval_records([{"patch_id": patch_id} for patch_id in patch_ids])
        return [approval for approval in approvals if approval.get("status") == "pending"]

    def _plan_summary(self, trace_matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            _event_summary(event)
            for item in trace_matches
            for event in item["events"]
            if str(event.get("event_type", "")).startswith("planning.")
        ]

    def _tool_calls(self, trace_matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            _event_summary(event)
            for item in trace_matches
            for event in item["events"]
            if str(event.get("event_type", ""))
            in {
                "agent.tool.requested",
                "agent.tool.observed",
                "command.received",
                "session.finished",
            }
        ]

    def _errors(self, state: RunState, trace_matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        errors = []
        if state.error_code:
            errors.append({"error_code": state.error_code, "message": state.message})
        for item in trace_matches:
            for event in item["events"]:
                payload = event.get("payload", {})
                event_type = str(event.get("event_type", ""))
                if event.get("level") == "error" or event_type.endswith(".failed"):
                    errors.append(_event_summary(event))
                elif isinstance(payload, dict) and payload.get("error_code"):
                    errors.append(_event_summary(event))
        return redact_value(errors)

    def _tests_run(self) -> list[dict[str, Any]]:
        eval_dir = self.layout.state_dir / "evals"
        if not eval_dir.exists():
            return []
        return [
            {"eval_report": path.name, "path": str(path), "size": path.stat().st_size}
            for path in sorted(eval_dir.glob("*.json"))
        ]

    def _audit_refs(self) -> list[str]:
        refs = []
        patch_audit = self.layout.audit_dir / "patch_records.jsonl"
        if patch_audit.exists():
            refs.append(str(patch_audit))
        approval_dir = self.layout.state_dir / "approval"
        for name in ("approval_requests.json", "approval_decisions.json"):
            path = approval_dir / name
            if path.exists():
                refs.append(str(path))
        return refs


def _read_lines(path: Path) -> list[str]:
    try:
        return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError:
        return []


def _event_matches_run(event: dict[str, Any], run_id: str) -> bool:
    if event.get("turn_id") == run_id:
        return True
    payload = event.get("payload", {})
    if not isinstance(payload, dict):
        return False
    return payload.get("run_id") == run_id or payload.get("agent_run_id") == run_id


def _event_summary(event: dict[str, Any]) -> dict[str, Any]:
    payload = event.get("payload", {})
    if not isinstance(payload, dict):
        payload = {}
    return redact_value(
        {
            "event_type": event.get("event_type"),
            "timestamp": event.get("timestamp"),
            "payload": payload,
        }
    )


def _first_timestamp(trace_matches: list[dict[str, Any]]) -> str | None:
    timestamps = [
        event.get("timestamp")
        for item in trace_matches
        for event in item["events"]
        if event.get("timestamp")
    ]
    return str(min(timestamps)) if timestamps else None


def _terminal_timestamp(trace_matches: list[dict[str, Any]]) -> str | None:
    terminal_types = {"agent.run.completed", "agent.run.failed", "agent.max_steps_exceeded"}
    timestamps = [
        event.get("timestamp")
        for item in trace_matches
        for event in item["events"]
        if event.get("event_type") in terminal_types and event.get("timestamp")
    ]
    return str(max(timestamps)) if timestamps else None


def _duration_ms(started_at: str | None, ended_at: str | None) -> int | None:
    if not started_at or not ended_at:
        return None
    try:
        start = datetime.fromisoformat(started_at)
        end = datetime.fromisoformat(ended_at)
    except ValueError:
        return None
    return int((end - start).total_seconds() * 1000)


def _list_str(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _state_sort_key(state: RunState) -> tuple[str, str]:
    return (state.started_at or "", state.run_id)
