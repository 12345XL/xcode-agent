from xcode_agent.agent import AgentTask
from xcode_agent.planning import FakePlanner, PlanRequest, TaskPlan


def test_fake_planner_returns_queued_plans_and_records_request(tmp_path):
    task = AgentTask.create("Fix tests", workspace=tmp_path)
    plan = TaskPlan.from_parts(
        task_id=task.task_id,
        goal="Fix tests",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Run pytest",
                "suggested_tools": ["run.pytest"],
            }
        ],
    )
    planner = FakePlanner([plan])
    request = PlanRequest.create(task=task, available_commands=["run.pytest"])

    response = planner.create_plan(request)

    assert response.status == "ok"
    assert response.plan is not None
    assert response.plan.plan_id == plan.plan_id
    assert planner.requests == [request]


def test_fake_planner_fallback_plan_when_empty(tmp_path):
    task = AgentTask.create("Inspect", workspace=tmp_path)
    planner = FakePlanner()

    response = planner.create_plan(
        PlanRequest.create(task=task, available_commands=["workspace.info"])
    )

    assert response.status == "ok"
    assert response.plan is not None
    assert response.plan.metadata["fallback"] is True
    assert response.plan.steps[0].suggested_tools == ["workspace.info"]


def test_fake_planner_can_fail_when_empty(tmp_path):
    task = AgentTask.create("Inspect", workspace=tmp_path)
    planner = FakePlanner(fail_when_empty=True)

    response = planner.create_plan(PlanRequest.create(task=task, available_commands=[]))

    assert response.status == "error"
    assert response.error_code == "planning.fake_planner_empty"
