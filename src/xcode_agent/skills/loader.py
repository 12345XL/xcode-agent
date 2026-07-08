from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from xcode_agent.events.event_bus import EventBus
from xcode_agent.skills.builtins import built_in_skills
from xcode_agent.skills.errors import SkillError
from xcode_agent.skills.model import Skill, SkillContextRule, SkillValidationRule


class SkillLoader:
    """Load Skill definitions without executing them."""

    def __init__(self, *, event_bus: EventBus | None = None, turn_id: str = "skill_loader") -> None:
        self.event_bus = event_bus
        self.turn_id = turn_id

    def load_builtins(self) -> list[Skill]:
        skills = built_in_skills()
        self._reject_duplicates(skills)
        self._emit_loaded(skills, source="builtins")
        return skills

    def load_from_mapping(self, data: Mapping[str, Any]) -> Skill:
        try:
            skill = Skill.create(
                name=self._required_string(data, "name"),
                description=self._required_string(data, "description"),
                triggers=self._string_list(data.get("triggers", []), "triggers"),
                recommended_tools=self._string_list(
                    data.get("recommended_tools", []),
                    "recommended_tools",
                ),
                context_rules=self._context_rules(data.get("context_rules", [])),
                validation_rules=self._validation_rules(data.get("validation_rules", [])),
                safety_rules=self._string_list(data.get("safety_rules", []), "safety_rules"),
                metadata=dict(data.get("metadata", {}))
                if isinstance(data.get("metadata", {}), Mapping)
                else {},
            )
            if isinstance(data.get("skill_id"), str) and data["skill_id"]:
                skill = replace(skill, skill_id=str(data["skill_id"]))
            self._emit_loaded([skill], source="mapping")
            return skill
        except SkillError as exc:
            self._emit_rejected(data.get("name"), exc.error_code, str(exc))
            raise
        except Exception as exc:
            self._emit_rejected(data.get("name"), "skill.invalid", str(exc))
            raise SkillError(str(exc), error_code="skill.invalid") from exc

    def load_many_from_mapping(self, data: Sequence[Mapping[str, Any]]) -> list[Skill]:
        skills = [self.load_from_mapping(item) for item in data]
        self._reject_duplicates(skills)
        return skills

    def load_from_json_file(self, path: str | Path) -> Skill | list[Skill]:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(payload, list):
            if not all(isinstance(item, Mapping) for item in payload):
                raise SkillError(
                    "Skill JSON list must contain objects.",
                    error_code="skill.invalid",
                )
            return self.load_many_from_mapping(payload)
        if isinstance(payload, Mapping):
            return self.load_from_mapping(payload)
        raise SkillError(
            "Skill JSON must be an object or list of objects.",
            error_code="skill.invalid",
        )

    def load_from_directory(self, path: str | Path) -> list[Skill]:
        skills: list[Skill] = []
        for json_path in sorted(Path(path).glob("*.json")):
            loaded = self.load_from_json_file(json_path)
            if isinstance(loaded, list):
                skills.extend(loaded)
            else:
                skills.append(loaded)
        self._reject_duplicates(skills)
        self._emit_loaded(skills, source="directory")
        return skills

    def _context_rules(self, value: Any) -> list[SkillContextRule]:
        if not isinstance(value, list):
            raise SkillError("context_rules must be a list.", error_code="skill.invalid")
        rules: list[SkillContextRule] = []
        for item in value:
            if not isinstance(item, Mapping):
                raise SkillError(
                    "context_rules entries must be objects.",
                    error_code="skill.invalid",
                )
            rules.append(
                SkillContextRule(
                    name=self._required_string(item, "name"),
                    include_patterns=self._string_list(
                        item.get("include_patterns", []),
                        "include_patterns",
                    ),
                    exclude_patterns=self._string_list(
                        item.get("exclude_patterns", []),
                        "exclude_patterns",
                    ),
                    max_chars=(
                        int(item["max_chars"])
                        if item.get("max_chars") is not None
                        else None
                    ),
                    metadata=dict(item.get("metadata", {}))
                    if isinstance(item.get("metadata", {}), Mapping)
                    else {},
                )
            )
        return rules

    def _validation_rules(self, value: Any) -> list[SkillValidationRule]:
        if not isinstance(value, list):
            raise SkillError("validation_rules must be a list.", error_code="skill.invalid")
        rules: list[SkillValidationRule] = []
        for item in value:
            if not isinstance(item, Mapping):
                raise SkillError(
                    "validation_rules entries must be objects.",
                    error_code="skill.invalid",
            )
            args = item.get("args", {})
            if not isinstance(args, Mapping):
                raise SkillError(
                    "validation rule args must be an object.",
                    error_code="skill.invalid",
                )
            rules.append(
                SkillValidationRule(
                    command_name=self._required_string(item, "command_name"),
                    args=dict(args),
                    required=bool(item.get("required", True)),
                    metadata=dict(item.get("metadata", {}))
                    if isinstance(item.get("metadata", {}), Mapping)
                    else {},
                )
            )
        return rules

    def _reject_duplicates(self, skills: Sequence[Skill]) -> None:
        names: set[str] = set()
        skill_ids: set[str] = set()
        for skill in skills:
            if skill.name in names or skill.skill_id in skill_ids:
                self._emit_rejected(skill.name, "skill.duplicate", "Duplicate skill definition.")
                raise SkillError(
                    f"Duplicate skill definition: {skill.name}",
                    error_code="skill.duplicate",
                )
            names.add(skill.name)
            skill_ids.add(skill.skill_id)

    def _required_string(self, data: Mapping[str, Any], key: str) -> str:
        value = data.get(key)
        if not isinstance(value, str) or not value:
            raise SkillError(f"{key} must be a non-empty string.", error_code="skill.invalid")
        return value

    def _string_list(self, value: Any, field_name: str) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise SkillError(f"{field_name} must be list[str].", error_code="skill.invalid")
        return [item for item in value if item]

    def _emit_loaded(self, skills: Sequence[Skill], *, source: str) -> None:
        if self.event_bus is None:
            return
        self.event_bus.emit(
            "skill.loaded",
            turn_id=self.turn_id,
            source="skills.loader",
            payload={
                "source": source,
                "skill_ids": [skill.skill_id for skill in skills],
                "skill_names": [skill.name for skill in skills],
                "count": len(skills),
            },
        )

    def _emit_rejected(self, name: Any, error_code: str, message: str) -> None:
        if self.event_bus is None:
            return
        self.event_bus.emit(
            "skill.rejected",
            turn_id=self.turn_id,
            source="skills.loader",
            payload={
                "skill_name": str(name) if name is not None else None,
                "error_code": error_code,
                "message": message,
            },
        )
