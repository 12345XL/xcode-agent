from xcode_agent.evals import EvalReporter, EvalResult


def test_eval_reporter_outputs_markdown_and_json():
    result = EvalResult(case_id="case_1", status="passed", assertions={"ok": True})
    reporter = EvalReporter()

    assert "case_1" in reporter.to_markdown([result])
    assert '"case_id": "case_1"' in reporter.to_json([result])

