from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from xcode_agent.approval.workflow import approval_store_for
from xcode_agent.cleanup.cleanup_plan import CleanupItem, item_for
from xcode_agent.cleanup.retention import older_than, parse_age
from xcode_agent.recovery import RunStateStore
from xcode_agent.reports.redaction import redact_value
from xcode_agent.workspace.workspace import Workspace


class CleanupExecutor:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.workspace = Workspace.load(self.root)
        self.layout = self.workspace.layout

    def run(
        self,
        *,
        category: str = "state",
        older_than_value: str = "30d",
        dry_run: bool = True,
        include_interrupted: bool = False,
    ) -> dict[str, Any]:
        age = parse_age(older_than_value)
        items = self.plan(
            category=category,
            age=age,
            include_interrupted=include_interrupted,
        )
        eligible = [item for item in items if not item.protected]
        deleted = []
        if not dry_run:
            for item in eligible:
                path = Path(item.path)
                if path.exists() and self._inside_state(path):
                    path.unlink()
                    deleted.append(item.to_dict())
            self._write_cleanup_report(category, older_than_value, eligible, deleted)
        return redact_value(
            {
                "ok": True,
                "dry_run": dry_run,
                "category": category,
                "older_than": older_than_value,
                "eligible_count": len(eligible),
                "protected_count": len(items) - len(eligible),
                "items": [item.to_dict() for item in items],
                "deleted": deleted,
            }
        )

    def plan(
        self,
        *,
        category: str,
        age: timedelta,
        include_interrupted: bool,
    ) -> list[CleanupItem]:
        items = []
        if category in {"state", "trace"}:
            items.extend(self._trace_items(age))
        if category in {"state", "checkpoint"}:
            items.extend(self._checkpoint_items(age, include_interrupted=include_interrupted))
        if category == "state":
            items.extend(self._report_items(age))
        return items

    def _trace_items(self, age: timedelta) -> list[CleanupItem]:
        trace_dir = self.layout.traces_dir
        if not trace_dir.exists():
            return []
        return [
            item_for(path, category="trace", reason="older than retention")
            for path in sorted(trace_dir.glob("*.jsonl"))
            if older_than(path.stat().st_mtime, age)
        ]

    def _checkpoint_items(
        self,
        age: timedelta,
        *,
        include_interrupted: bool,
    ) -> list[CleanupItem]:
        checkpoints_dir = self.layout.checkpoints_dir
        if not checkpoints_dir.exists():
            return []
        protected_runs = self._protected_run_ids(include_interrupted=include_interrupted)
        items = []
        for path in sorted(checkpoints_dir.glob("**/*.json")):
            if not older_than(path.stat().st_mtime, age):
                continue
            run_id = path.parent.name
            protected = run_id in protected_runs
            reason = "protected active/interrupted run" if protected else "older than retention"
            items.append(
                item_for(
                    path,
                    category="checkpoint",
                    reason=reason,
                    protected=protected,
                )
            )
        return items

    def _report_items(self, age: timedelta) -> list[CleanupItem]:
        reports_dir = self.layout.state_dir / "reports"
        if not reports_dir.exists():
            return []
        return [
            item_for(path, category="report", reason="older than retention")
            for path in sorted(reports_dir.glob("*"))
            if path.is_file() and older_than(path.stat().st_mtime, age)
        ]

    def _protected_run_ids(self, *, include_interrupted: bool) -> set[str]:
        protected_statuses = {"running", "resumable"}
        if not include_interrupted:
            protected_statuses.add("interrupted")
        return {
            state.run_id
            for state in RunStateStore(self.root).list()
            if state.status in protected_statuses
        }

    def _pending_approval_patch_ids(self) -> set[str]:
        store = approval_store_for(self.root)
        decisions = {decision.approval_id for decision in store.list_decisions()}
        return {
            request.patch_id
            for request in store.list_requests()
            if request.approval_id not in decisions and request.patch_id is not None
        }

    def _inside_state(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.layout.state_dir.resolve())
        except ValueError:
            return False
        return True

    def _write_cleanup_report(
        self,
        category: str,
        older_than_value: str,
        eligible: list[CleanupItem],
        deleted: list[dict[str, Any]],
    ) -> None:
        report_dir = self.layout.state_dir / "cleanup"
        report_dir.mkdir(parents=True, exist_ok=True)
        path = report_dir / f"cleanup-report-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}.json"
        path.write_text(
            json.dumps(
                redact_value(
                    {
                        "category": category,
                        "older_than": older_than_value,
                        "eligible": [item.to_dict() for item in eligible],
                        "deleted": deleted,
                    }
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
