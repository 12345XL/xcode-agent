from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from xcode_agent.state.backup import backup_state_file
from xcode_agent.state.integrity import StateDoctor, StateProblem


@dataclass(frozen=True)
class RepairAction:
    action: str
    path: str
    dry_run: bool
    backup_path: str | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StateRepair:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def run(self, *, dry_run: bool = True) -> dict[str, Any]:
        problems = [problem for problem in StateDoctor(self.root).problems() if problem.repairable]
        actions = []
        for problem in problems:
            actions.append(self._repair_problem(problem, dry_run=dry_run))
        return {
            "ok": True,
            "dry_run": dry_run,
            "action_count": len(actions),
            "actions": [action.to_dict() for action in actions],
        }

    def _repair_problem(self, problem: StateProblem, *, dry_run: bool) -> RepairAction:
        path = Path(problem.path)
        if dry_run:
            return RepairAction(
                action=self._action_for(problem),
                path=str(path),
                dry_run=True,
                message=f"would {self._action_for(problem)}",
            )
        backup = backup_state_file(path)
        if path.suffix == ".jsonl":
            self._rewrite_jsonl_without_bad_lines(path)
            action = "rewrite malformed JSONL records"
        elif path.name in {"approval_requests.json", "approval_decisions.json"}:
            path.write_text("[]\n", encoding="utf-8")
            action = "rewrite approval list JSON"
        else:
            quarantine = path.with_name(f"{path.name}.quarantined")
            path.replace(quarantine)
            action = "quarantine malformed JSON"
        return RepairAction(
            action=action,
            path=str(path),
            dry_run=False,
            backup_path=str(backup),
            message="state file backed up before repair",
        )

    def _action_for(self, problem: StateProblem) -> str:
        if problem.path.endswith(".jsonl"):
            return "backup file and remove malformed JSONL records"
        if Path(problem.path).name in {"approval_requests.json", "approval_decisions.json"}:
            return "backup file and rewrite approval list JSON"
        return "backup file and quarantine malformed JSON"

    def _rewrite_jsonl_without_bad_lines(self, path: Path) -> None:
        valid_rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                json.loads(line)
            except json.JSONDecodeError:
                continue
            valid_rows.append(line)
        path.write_text("\n".join(valid_rows) + ("\n" if valid_rows else ""), encoding="utf-8")
