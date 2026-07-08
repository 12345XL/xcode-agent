from __future__ import annotations

import tempfile
from pathlib import Path

from xcode_agent.agent import AgentRuntime
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.evals.assertions import evaluate_assertion
from xcode_agent.evals.errors import EvalError
from xcode_agent.evals.models import EvalCase, EvalResult, EvalSuite
from xcode_agent.llm.client import LLMClient
from xcode_agent.llm.runtime import resolve_llm
from xcode_agent.planning import Planner
from xcode_agent.workspace.workspace import Workspace


class EvalRunner:
    def __init__(
        self,
        root: str | Path = ".",
        *,
        model_profile: str | None = None,
        llm_client: LLMClient | None = None,
        model: str | None = None,
        planner: Planner | None = None,
        fake_responses: list[str] | None = None,
    ) -> None:
        self.root = Path(root)
        self.model_profile = model_profile
        self.llm_client = llm_client
        self.model = model
        self.planner = planner
        self.fake_responses = fake_responses

    def run_suite(self, suite: EvalSuite) -> list[EvalResult]:
        return [self.run_case(case) for case in suite.cases]

    def run_case(self, case: EvalCase) -> EvalResult:
        try:
            workspace = self._workspace_for(case)
            if self.llm_client is None:
                resolved = resolve_llm(
                    self.root,
                    profile_name=self.model_profile,
                    fake_responses=self.fake_responses,
                )
                llm_client = resolved.client
                model = resolved.profile.model
                model_profile = resolved.profile.name
            else:
                llm_client = self.llm_client
                model = self.model
                model_profile = self.model_profile
            runtime = AgentRuntime(
                llm_client=llm_client,
                session_runtime=SessionRuntime(default_command_registry()),
                model=model,
                model_profile=model_profile,
            )
            result = runtime.run_planned(
                case.task,
                workspace=workspace,
                cwd=workspace,
                planner=self.planner,
            )
            assertions = {
                name: evaluate_assertion(name, result, case.expected)
                for name in case.assertions
            }
            status = "passed" if all(assertions.values()) else "failed"
            return EvalResult(
                case_id=case.case_id,
                status=status,
                assertions=assertions,
                run_id=result.run_id,
                error_code=None if status == "passed" else "eval.assertion_failed",
                metadata={"workspace": str(workspace)},
            )
        except Exception as exc:
            return EvalResult(
                case_id=case.case_id,
                status="error",
                assertions={},
                error_code=getattr(exc, "error_code", "eval.case_error"),
                metadata={"error": str(exc)},
            )

    def _workspace_for(self, case: EvalCase) -> Path:
        if case.workspace_fixture:
            path = Path(case.workspace_fixture).resolve()
        else:
            path = Path(tempfile.mkdtemp(prefix="xcode-agent-eval-")).resolve()
        if path.exists() and not path.is_dir():
            raise EvalError(
                "Eval workspace fixture must be a directory.",
                error_code="eval.fixture_invalid",
            )
        path.mkdir(parents=True, exist_ok=True)
        Workspace.init(path)
        return path
