from xcode_agent.evals import EvalCase, EvalReporter, EvalRunner, EvalSuite
from xcode_agent.llm import FakeLLMClient
from xcode_agent.planning import FakePlanner


def _runner() -> EvalRunner:
    return EvalRunner(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}']),
        planner=FakePlanner(),
    )


def test_eval_runner_runs_case_without_modifying_source():
    case = EvalCase.create(
        name="smoke",
        task="Inspect workspace",
        assertions=["final_status_ok", "plan_created", "context_budget_respected"],
    )
    suite = EvalSuite.create(name="suite", cases=[case])

    results = _runner().run_suite(suite)

    assert results[0].status == "passed"
    assert results[0].run_id


def test_eval_runner_marks_assertion_failure():
    case = EvalCase.create(
        name="failure",
        task="Inspect workspace",
        assertions=["unknown_assertion"],
    )

    result = _runner().run_case(case)

    assert result.status == "failed"
    assert result.error_code == "eval.assertion_failed"
    assert result.assertions == {"unknown_assertion": False}


def test_eval_runner_marks_invalid_fixture_as_error(tmp_path):
    fixture_file = tmp_path / "fixture.txt"
    fixture_file.write_text("not a workspace directory", encoding="utf-8")
    case = EvalCase.create(
        name="error",
        task="Inspect workspace",
        workspace_fixture=str(fixture_file),
        assertions=["final_status_ok"],
    )

    result = _runner().run_case(case)

    assert result.status == "error"
    assert result.error_code == "eval.fixture_invalid"


def test_eval_reporter_outputs_failed_and_error_results(tmp_path):
    failed = _runner().run_case(
        EvalCase.create(name="failure", task="Inspect workspace", assertions=["missing"])
    )
    fixture_file = tmp_path / "fixture.txt"
    fixture_file.write_text("not a workspace directory", encoding="utf-8")
    errored = _runner().run_case(
        EvalCase.create(
            name="error",
            task="Inspect workspace",
            workspace_fixture=str(fixture_file),
        )
    )

    markdown = EvalReporter().to_markdown([failed, errored])

    assert "failed" in markdown
    assert "error" in markdown
    assert "eval.assertion_failed" in markdown
    assert "eval.fixture_invalid" in markdown
