from xcode_agent.planning import (
    PlanResult,
    PlanStatus,
    PlanStep,
    PlanStepStatus,
    TaskPlan,
)


def test_plan_models_have_ids_statuses_and_serialize():
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="Fix tests",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Run tests",
                "suggested_tools": ["run.pytest"],
                "required_context": ["test output"],
                "success_criteria": ["failure captured"],
            }
        ],
    )

    data = plan.to_dict()
    restored = TaskPlan.from_dict(data)

    assert plan.plan_id.startswith("plan_")
    assert plan.steps[0].step_id.startswith("pst_")
    assert plan.status == PlanStatus.READY
    assert plan.steps[0].status == PlanStepStatus.PENDING
    assert restored.to_dict() == data


def test_plan_step_create_and_status_update():
    step = PlanStep.create(
        plan_id="plan_1",
        index=1,
        kind="verify",
        description="Run validation",
        suggested_tools=["run.ruff"],
    )

    assert step.with_status(PlanStepStatus.COMPLETED).status == PlanStepStatus.COMPLETED


def test_plan_result_success_and_failure():
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="Inspect",
        step_specs=[
            {
                "kind": "summarize",
                "description": "Summarize",
                "suggested_tools": [],
            }
        ],
    )

    assert PlanResult.success(plan).to_dict()["ok"] is True
    failure = PlanResult.failure("planning.invalid_plan", "bad")
    assert failure.to_dict()["error"]["error_code"] == "planning.invalid_plan"
