from xcode_agent.agent.parser import DEFAULT_ALLOWED_COMMANDS
from xcode_agent.skills import built_in_skills, default_skill_registry


def test_builtin_skills_are_safe_and_registered():
    skills = built_in_skills()

    assert len(skills) >= 5
    assert {skill.name for skill in skills}.issuperset(
        {
            "pytest_fix",
            "ruff_fix",
            "compile_validation",
            "patch_edit",
            "docs_update",
            "workspace_security",
        }
    )
    for skill in skills:
        assert skill.triggers
        assert skill.recommended_tools
        assert skill.safety_rules
        assert set(skill.recommended_tools).issubset(DEFAULT_ALLOWED_COMMANDS)


def test_patch_edit_builtin_enforces_patch_flow_language():
    skill = default_skill_registry().get("patch_edit")

    assert skill is not None
    assert {"patch.create", "patch.preview", "patch.apply", "patch.rollback"}.issubset(
        skill.recommended_tools
    )
    assert "patch.create" in " ".join(skill.safety_rules)
