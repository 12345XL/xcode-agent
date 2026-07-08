from __future__ import annotations

from xcode_agent.agent.observations import AgentObservation
from xcode_agent.events.event_bus import EventBus
from xcode_agent.planning.models import TaskPlan
from xcode_agent.skills.errors import SkillError
from xcode_agent.skills.matcher import SkillMatcher
from xcode_agent.skills.model import Skill


class SkillRegistry:
    def __init__(
        self,
        skills: list[Skill] | None = None,
        *,
        event_bus: EventBus | None = None,
        turn_id: str = "skill_registry",
    ) -> None:
        self._skills: dict[str, Skill] = {}
        self.matcher = SkillMatcher()
        self.event_bus = event_bus
        self.turn_id = turn_id
        for skill in skills or []:
            self.register(skill)

    def register(self, skill: Skill) -> None:
        if skill.name in self._skills:
            raise SkillError(
                f"Skill already registered: {skill.name}",
                error_code="skill.duplicate",
            )
        self._skills[skill.name] = skill

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def list(self) -> list[Skill]:
        return list(self._skills.values())

    def match(
        self,
        task_text: str,
        observations: list[AgentObservation] | None = None,
        plan: TaskPlan | None = None,
    ) -> list[Skill]:
        self._emit(
            "skill.match.requested",
            {
                "task_text": task_text,
                "plan_id": plan.plan_id if plan else None,
            },
        )
        matches = self.matcher.match(
            self.list(),
            task_text=task_text,
            observations=observations,
            plan=plan,
        )
        self._emit(
            "skill.matched",
            {
                "skill_ids": [skill.skill_id for skill in matches],
                "skill_names": [skill.name for skill in matches],
                "match_count": len(matches),
                "plan_id": plan.plan_id if plan else None,
            },
        )
        return matches

    def _emit(self, event_type: str, payload: dict) -> None:
        if self.event_bus is None:
            return
        self.event_bus.emit(
            event_type,
            turn_id=self.turn_id,
            source="skills.registry",
            payload=payload,
        )
