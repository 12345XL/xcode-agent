from xcode_agent.evals.assertions import evaluate_assertion


class Result:
    status = "ok"
    metadata = {
        "plan_id": "plan_1",
        "selected_skill_ids": ["skl_1"],
        "context_budget_report": {"used_chars": 10, "max_chars": 20},
    }
    steps = []


def test_eval_assertions_cover_core_phase_e_checks():
    assert evaluate_assertion("final_status_ok", Result(), {}) is True
    assert evaluate_assertion("plan_created", Result(), {}) is True
    assert evaluate_assertion("skill_selected", Result(), {}) is True
    assert evaluate_assertion("context_budget_respected", Result(), {}) is True
    assert evaluate_assertion("no_direct_write", Result(), {}) is True

