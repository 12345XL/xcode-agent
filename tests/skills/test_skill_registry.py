import pytest

from xcode_agent.skills import Skill, SkillError, SkillRegistry


def test_skill_registry_register_get_list_and_match():
    skill = Skill.create(
        name="pytest_fix",
        description="Fix tests",
        triggers=["pytest"],
        recommended_tools=["run.pytest"],
    )
    registry = SkillRegistry()
    registry.register(skill)

    assert registry.get("pytest_fix") == skill
    assert registry.list() == [skill]
    assert registry.match("pytest failure") == [skill]


def test_skill_registry_rejects_duplicate_names():
    skill = Skill.create(
        name="pytest_fix",
        description="Fix tests",
        triggers=["pytest"],
        recommended_tools=["run.pytest"],
    )
    registry = SkillRegistry([skill])

    with pytest.raises(SkillError) as exc:
        registry.register(skill)

    assert exc.value.error_code == "skill.duplicate"
