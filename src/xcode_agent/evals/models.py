from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from xcode_agent.core.ids import new_id


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    name: str
    task: str
    workspace_fixture: str | None = None
    expected: dict[str, Any] = field(default_factory=dict)
    assertions: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        name: str,
        task: str,
        workspace_fixture: str | None = None,
        expected: dict[str, Any] | None = None,
        assertions: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> EvalCase:
        return cls(
            case_id=new_id("evalcase"),
            name=name,
            task=task,
            workspace_fixture=workspace_fixture,
            expected=expected or {},
            assertions=assertions or [],
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "name": self.name,
            "task": self.task,
            "workspace_fixture": self.workspace_fixture,
            "expected": self.expected,
            "assertions": self.assertions,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class EvalSuite:
    suite_id: str
    name: str
    cases: list[EvalCase]
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(cls, *, name: str, cases: list[EvalCase]) -> EvalSuite:
        return cls(suite_id=new_id("evalsuite"), name=name, cases=cases)


@dataclass(frozen=True)
class EvalResult:
    case_id: str
    status: Literal["passed", "failed", "error"]
    assertions: dict[str, bool]
    run_id: str | None = None
    error_code: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "status": self.status,
            "assertions": self.assertions,
            "run_id": self.run_id,
            "error_code": self.error_code,
            "metadata": self.metadata,
        }

