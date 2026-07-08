from __future__ import annotations

from xcode_agent.events.event_bus import EventBus
from xcode_agent.skills.model import Skill, SkillContextRule, SkillValidationRule
from xcode_agent.skills.registry import SkillRegistry


def built_in_skills() -> list[Skill]:
    return [
        Skill.create(
            name="pytest_fix",
            description="Fix failing pytest tests safely.",
            triggers=["pytest", "failing test", "test failed", "assertion"],
            recommended_tools=[
                "run.pytest",
                "git.diff",
                "patch.create",
                "patch.preview",
                "patch.apply",
                "run.pytest",
                "run.ruff",
            ],
            context_rules=[
                SkillContextRule(
                    name="pytest_failure_context",
                    include_patterns=["pytest", "traceback", "tests/", "AssertionError"],
                    max_chars=16_000,
                )
            ],
            validation_rules=[
                SkillValidationRule("run.pytest", {"paths": ["tests"]}, required=True),
                SkillValidationRule("run.ruff", {"paths": ["."]}, required=True),
            ],
            safety_rules=[
                "Inspect failing tests before editing.",
                "All file edits must go through patch.create, patch.preview, and patch.apply.",
            ],
        ),
        Skill.create(
            name="ruff_fix",
            description="Fix ruff lint failures safely.",
            triggers=["ruff", "lint", "format", "import order"],
            recommended_tools=[
                "run.ruff",
                "git.diff",
                "patch.create",
                "patch.preview",
                "patch.apply",
            ],
            context_rules=[
                SkillContextRule(
                    name="ruff_context",
                    include_patterns=["ruff", "lint", "src/", "tests/"],
                    max_chars=12_000,
                )
            ],
            validation_rules=[SkillValidationRule("run.ruff", {"paths": ["."]}, required=True)],
            safety_rules=["Do not bypass lint validation after applying a patch."],
        ),
        Skill.create(
            name="compile_validation",
            description="Validate Python syntax using compileall.",
            triggers=["compile", "syntax", "compileall", "import error"],
            recommended_tools=["run.compileall"],
            validation_rules=[
                SkillValidationRule("run.compileall", {"paths": ["src", "tests"]}, required=True)
            ],
            safety_rules=["Use controlled compileall command instead of arbitrary shell."],
        ),
        Skill.create(
            name="patch_edit",
            description="Safely edit files using the Phase B patch flow.",
            triggers=["edit", "modify", "patch", "change file", "update file"],
            recommended_tools=[
                "git.diff",
                "patch.create",
                "patch.preview",
                "patch.apply",
                "patch.rollback",
            ],
            context_rules=[
                SkillContextRule(
                    name="patch_context",
                    include_patterns=["diff", "patch", "target file", "audit"],
                    max_chars=14_000,
                )
            ],
            validation_rules=[SkillValidationRule("git.diff", {}, required=False)],
            safety_rules=[
                "File modification must use patch.create, patch.preview, patch.apply, "
                "or patch.rollback.",
                "Never write project files directly from a skill.",
            ],
        ),
        Skill.create(
            name="docs_update",
            description="Update project documentation while preserving phase boundaries.",
            triggers=["docs", "documentation", "readme", "xcode.md", "acceptance report"],
            recommended_tools=["git.diff", "patch.create", "patch.preview", "patch.apply"],
            context_rules=[
                SkillContextRule(
                    name="docs_context",
                    include_patterns=["README.md", "XCODE.md", "docs/", "phase"],
                    max_chars=18_000,
                )
            ],
            validation_rules=[SkillValidationRule("git.diff", {}, required=False)],
            safety_rules=[
                "Do not change phase definitions or roadmap meaning without user confirmation.",
                "Documentation edits still use patch flow.",
            ],
        ),
        Skill.create(
            name="workspace_security",
            description=(
                "Respect workspace boundaries, permissions, and state directory protections."
            ),
            triggers=["security", "workspace", "permission", "path", "safe"],
            recommended_tools=["workspace.info", "tool.list"],
            context_rules=[
                SkillContextRule(
                    name="workspace_security_context",
                    include_patterns=["XCODE.md", "workspace", "permission", "safety"],
                    max_chars=12_000,
                )
            ],
            safety_rules=[
                "SessionRuntime must execute tool calls.",
                "PermissionPipeline remains enforced.",
                "Workspace path guard decides workspace boundary access.",
            ],
        ),
    ]


def default_skill_registry(
    *,
    event_bus: EventBus | None = None,
    turn_id: str = "skill_registry",
) -> SkillRegistry:
    return SkillRegistry(built_in_skills(), event_bus=event_bus, turn_id=turn_id)
