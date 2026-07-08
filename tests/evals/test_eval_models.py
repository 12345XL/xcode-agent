from xcode_agent.evals import EvalCase, EvalSuite


def test_eval_models_create_ids():
    case = EvalCase.create(name="smoke", task="Inspect")
    suite = EvalSuite.create(name="suite", cases=[case])

    assert case.case_id.startswith("evalcase_")
    assert suite.suite_id.startswith("evalsuite_")

