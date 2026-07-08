from __future__ import annotations

from xcode_agent.agent.observations import AgentObservation
from xcode_agent.planning.models import TaskPlan
from xcode_agent.skills.model import Skill


class SkillMatcher:
    def match(
        self,
        skills: list[Skill],
        *,
        task_text: str,
        observations: list[AgentObservation] | None = None,
        plan: TaskPlan | None = None,
    ) -> list[Skill]:
        trigger_haystack = self._normalize(
            " ".join(
                [
                    task_text,
                    " ".join(observation.summary for observation in observations or []),
                ]
            )
        )
        scored: list[tuple[int, str, Skill]] = []
        plan_tools = {
            tool for step in (plan.steps if plan else []) for tool in step.suggested_tools
        }
        for skill in skills:
            score = 0
            for trigger in skill.triggers:
                if self._normalize(trigger) in trigger_haystack:
                    score += 3
            score += len(plan_tools.intersection(skill.recommended_tools))
            if score:
                scored.append((score, skill.name, skill))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [skill for _, _, skill in scored]

    def _normalize(self, text: str) -> str:
        return text.lower()

    def _plan_text(self, plan: TaskPlan | None) -> str:
        if plan is None:
            return ""
        parts = [plan.goal]
        for step in plan.steps:
            parts.extend(
                [
                    step.kind,
                    step.description,
                    " ".join(step.suggested_tools),
                    " ".join(step.required_context),
                ]
            )
        return " ".join(parts)
