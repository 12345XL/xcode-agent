import pytest

from xcode_agent.skills import Skill, SkillContextRule, SkillError, SkillValidationRule


def test_skill_model_serializes_and_validates_tools():
    skill = Skill.create(
        name="pytest_fix",
        description="Fix tests",
        triggers=["pytest"],
        recommended_tools=["run.pytest"],
        context_rules=[SkillContextRule("failures", ["pytest"], [], 1000)],
        validation_rules=[SkillValidationRule("run.pytest", required=True)],
        safety_rules=["Use patch flow."],
    )

    data = skill.to_dict()

    assert data["skill_id"].startswith("skl_")
    assert data["recommended_tools"] == ["run.pytest"]
    assert data["validation_rules"][0]["command_name"] == "run.pytest"


def test_skill_rejects_unknown_or_shell_tools():
    with pytest.raises(SkillError) as unknown:
        Skill.create(
            name="bad",
            description="Bad",
            triggers=["bad"],
            recommended_tools=["unknown.tool"],
        )
    with pytest.raises(SkillError) as shell:
        Skill.create(
            name="shell",
            description="Bad",
            triggers=["shell"],
            recommended_tools=["bash"],
        )

    assert unknown.value.error_code == "skill.unknown_tool"
    assert shell.value.error_code == "skill.disallowed_tool"
