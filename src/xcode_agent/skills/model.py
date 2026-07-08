from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from xcode_agent.agent.parser import DEFAULT_ALLOWED_COMMANDS
from xcode_agent.core.ids import new_id
from xcode_agent.skills.errors import SkillError

DISALLOWED_SKILL_TOOLS = {
    "shell",
    "bash",
    "powershell",
    "cmd",
    "terminal",
    "run.shell",
    "run.bash",
    "run.powershell",
}


@dataclass(frozen=True)
class SkillContextRule:
    name: str
    include_patterns: list[str] = field(default_factory=list)
    exclude_patterns: list[str] = field(default_factory=list)
    max_chars: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "include_patterns": self.include_patterns,
            "exclude_patterns": self.exclude_patterns,
            "max_chars": self.max_chars,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class SkillValidationRule:
    command_name: str
    args: dict[str, Any] = field(default_factory=dict)
    required: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_name": self.command_name,
            "args": self.args,
            "required": self.required,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class Skill:
    skill_id: str
    name: str
    description: str
    triggers: list[str]
    recommended_tools: list[str]
    context_rules: list[SkillContextRule] = field(default_factory=list)
    validation_rules: list[SkillValidationRule] = field(default_factory=list)
    safety_rules: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        name: str,
        description: str,
        triggers: list[str],
        recommended_tools: list[str],
        context_rules: list[SkillContextRule] | None = None,
        validation_rules: list[SkillValidationRule] | None = None,
        safety_rules: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        allowed_commands: set[str] | None = None,
    ) -> Skill:
        allowed = allowed_commands or set(DEFAULT_ALLOWED_COMMANDS)
        _validate_tools(recommended_tools, allowed)
        for rule in validation_rules or []:
            _validate_tools([rule.command_name], allowed)
        return cls(
            skill_id=new_id("skl"),
            name=name,
            description=description,
            triggers=triggers,
            recommended_tools=recommended_tools,
            context_rules=context_rules or [],
            validation_rules=validation_rules or [],
            safety_rules=safety_rules or [],
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "description": self.description,
            "triggers": self.triggers,
            "recommended_tools": self.recommended_tools,
            "context_rules": [rule.to_dict() for rule in self.context_rules],
            "validation_rules": [rule.to_dict() for rule in self.validation_rules],
            "safety_rules": self.safety_rules,
            "metadata": self.metadata,
        }


def _validate_tools(tool_names: list[str], allowed_commands: set[str]) -> None:
    for tool_name in tool_names:
        if tool_name.lower() in DISALLOWED_SKILL_TOOLS:
            raise SkillError(
                f"Skill recommends disallowed tool: {tool_name}",
                error_code="skill.disallowed_tool",
            )
        if tool_name not in allowed_commands:
            raise SkillError(
                f"Skill recommends unknown command: {tool_name}",
                error_code="skill.unknown_tool",
            )
