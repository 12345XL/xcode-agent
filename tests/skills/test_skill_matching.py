from xcode_agent.agent.observations import AgentObservation
from xcode_agent.planning import TaskPlan
from xcode_agent.skills import Skill, SkillMatcher


def test_skill_matcher_uses_task_observation_and_plan_tools():
    pytest_skill = Skill.create(
        name="pytest_fix",
        description="Fix tests",
        triggers=["pytest"],
        recommended_tools=["run.pytest"],
    )
    patch_skill = Skill.create(
        name="patch_edit",
        description="Patch safely",
        triggers=["edit"],
        recommended_tools=["patch.create"],
    )
    plan = TaskPlan.from_parts(
        task_id="task_1",
        goal="Fix failure",
        step_specs=[
            {
                "kind": "edit",
                "description": "Patch source",
                "suggested_tools": ["patch.create"],
            }
        ],
    )
    observation = AgentObservation.error(
        "act_1",
        error_code="run.pytest.failed",
        summary="pytest failed in tests/test_app.py",
    )

    matches = SkillMatcher().match(
        [patch_skill, pytest_skill],
        task_text="Fix test failure",
        observations=[observation],
        plan=plan,
    )

    assert [skill.name for skill in matches] == ["pytest_fix", "patch_edit"]
