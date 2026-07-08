from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from xcode_agent.state.schema import (
    APPROVAL_DECISION_KEYS,
    APPROVAL_REQUEST_KEYS,
    CHECKPOINT_REQUIRED_KEYS,
    PATCH_AUDIT_KEYS,
    RUN_STATE_KEYS,
)


@dataclass(frozen=True)
class StateProblem:
    problem_type: str
    path: str
    severity: str
    repairable: bool
    recommended_action: str
    message: str
    line: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StateDoctor:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.state_dir = self.root / ".xcode"

    def check(self) -> dict[str, Any]:
        problems = self.problems()
        status = _status_for(problems)
        return {
            "status": status,
            "root": str(self.root),
            "state_dir": str(self.state_dir),
            "problem_count": len(problems),
            "problems": [problem.to_dict() for problem in problems],
        }

    def problems(self) -> list[StateProblem]:
        if not self.state_dir.exists():
            return []
        problems: list[StateProblem] = []
        problems.extend(self._check_checkpoints())
        problems.extend(self._check_traces())
        problems.extend(self._check_approvals())
        problems.extend(self._check_patch_audit())
        problems.extend(self._check_runs())
        return problems

    def _check_checkpoints(self) -> list[StateProblem]:
        problems = []
        for path in sorted((self.state_dir / "checkpoints").glob("**/*.json")):
            data, problem = self._read_json(path, "corrupted_checkpoint")
            if problem:
                problems.append(problem)
                continue
            if isinstance(data, dict):
                missing = CHECKPOINT_REQUIRED_KEYS - set(data)
                if missing:
                    problems.append(
                        self._schema_problem(path, "checkpoint_schema", sorted(missing))
                    )
        return problems

    def _check_traces(self) -> list[StateProblem]:
        return [
            problem
            for path in sorted((self.state_dir / "traces").glob("*.jsonl"))
            for problem in self._check_jsonl(path, "corrupted_trace")
        ]

    def _check_approvals(self) -> list[StateProblem]:
        approval_dir = self.state_dir / "approval"
        checks = [
            (approval_dir / "approval_requests.json", APPROVAL_REQUEST_KEYS, "corrupted_approval"),
            (
                approval_dir / "approval_decisions.json",
                APPROVAL_DECISION_KEYS,
                "corrupted_approval",
            ),
        ]
        problems = []
        for path, required, problem_type in checks:
            if not path.exists():
                continue
            data, problem = self._read_json(path, problem_type)
            if problem:
                problems.append(problem)
                continue
            if not isinstance(data, list):
                problems.append(
                    StateProblem(
                        problem_type=problem_type,
                        path=str(path),
                        severity="FAIL",
                        repairable=True,
                        recommended_action="repair approval list JSON",
                        message="Approval state must be a JSON list.",
                    )
                )
                continue
            for index, item in enumerate(data):
                if not isinstance(item, dict):
                    problems.append(self._schema_problem(path, "approval_schema", ["dict"], index))
                    continue
                missing = required - set(item)
                if missing:
                    problems.append(
                        self._schema_problem(path, "approval_schema", sorted(missing), index)
                    )
        return problems

    def _check_patch_audit(self) -> list[StateProblem]:
        return self._check_jsonl(
            self.state_dir / "audit" / "patch_records.jsonl",
            "corrupted_patch_audit",
        )

    def _check_runs(self) -> list[StateProblem]:
        problems = []
        for path in sorted((self.state_dir / "runs").glob("*.json")):
            data, problem = self._read_json(path, "corrupted_run_state")
            if problem:
                problems.append(problem)
                continue
            if isinstance(data, dict):
                missing = RUN_STATE_KEYS - set(data)
                if missing:
                    problems.append(self._schema_problem(path, "run_state_schema", sorted(missing)))
        return problems

    def _read_json(
        self,
        path: Path,
        problem_type: str,
    ) -> tuple[Any | None, StateProblem | None]:
        try:
            return json.loads(path.read_text(encoding="utf-8")), None
        except (OSError, json.JSONDecodeError) as exc:
            return None, StateProblem(
                problem_type=problem_type,
                path=str(path),
                severity="FAIL",
                repairable=True,
                recommended_action="backup and quarantine or rewrite malformed JSON",
                message=str(exc),
            )

    def _check_jsonl(self, path: Path, problem_type: str) -> list[StateProblem]:
        if not path.exists():
            return []
        problems = []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            return [
                StateProblem(
                    problem_type=problem_type,
                    path=str(path),
                    severity="FAIL",
                    repairable=False,
                    recommended_action="check file permissions",
                    message=str(exc),
                )
            ]
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                problems.append(
                    StateProblem(
                        problem_type=problem_type,
                        path=str(path),
                        severity="FAIL",
                        repairable=True,
                        recommended_action="backup and remove malformed JSONL records",
                        message=str(exc),
                        line=line_number,
                    )
                )
                continue
            if problem_type == "corrupted_patch_audit" and isinstance(item, dict):
                missing = PATCH_AUDIT_KEYS - set(item)
                if missing:
                    problems.append(
                        self._schema_problem(
                            path,
                            "patch_audit_schema",
                            sorted(missing),
                            line_number,
                        )
                    )
        return problems

    def _schema_problem(
        self,
        path: Path,
        problem_type: str,
        missing: list[str],
        line: int | None = None,
    ) -> StateProblem:
        return StateProblem(
            problem_type=problem_type,
            path=str(path),
            severity="WARN",
            repairable=False,
            recommended_action="inspect state schema before manual repair",
            message=f"Missing required keys: {', '.join(missing)}",
            line=line,
        )


def _status_for(problems: list[StateProblem]) -> str:
    if any(problem.severity == "FAIL" for problem in problems):
        return "FAIL"
    if problems:
        return "WARN"
    return "PASS"
