from __future__ import annotations

import re

from xcode_agent.context.models_v2 import ContextItem, ContextRequest


class ContextRanker:
    def rank(self, items: list[ContextItem], request: ContextRequest) -> list[ContextItem]:
        keywords = self._keywords(request)
        ranked = [self._rank_item(item, keywords, request) for item in items]
        return sorted(ranked, key=lambda item: (-item.relevance_score, item.title))

    def _rank_item(
        self,
        item: ContextItem,
        keywords: set[str],
        request: ContextRequest,
    ) -> ContextItem:
        if item.metadata.get("sticky"):
            return item.with_rank(
                relevance_score=max(item.relevance_score, 100.0),
                reason=item.reason or "Required safety, plan, skill, or command context.",
            )

        haystack = f"{item.title}\n{item.content}".lower()
        score = 0.0
        reasons: list[str] = []
        hits = [keyword for keyword in keywords if keyword and keyword in haystack]
        if hits:
            score += min(len(hits), 8) * 5
            reasons.append("matches task/plan keywords")
        for skill in request.selected_skills:
            trigger_hits = [trigger for trigger in skill.triggers if trigger.lower() in haystack]
            if trigger_hits:
                score += min(len(trigger_hits), 4) * 4
                reasons.append(f"matches skill {skill.name}")
        if "failed" in haystack or "traceback" in haystack or "assertionerror" in haystack:
            score += 12
            reasons.append("captures recent failure context")
        if item.source.startswith("docs/"):
            score += 2
        return item.with_rank(
            relevance_score=score,
            reason="; ".join(dict.fromkeys(reasons)) or "available background context",
        )

    def _keywords(self, request: ContextRequest) -> set[str]:
        text_parts = [request.task.text]
        if request.plan is not None:
            text_parts.append(request.plan.goal)
            for step in request.plan.steps:
                text_parts.extend([step.description, " ".join(step.required_context)])
        for skill in request.selected_skills:
            text_parts.extend(skill.triggers)
            for context_rule in skill.context_rules:
                text_parts.extend(context_rule.include_patterns)
        text = " ".join(text_parts).lower()
        return {word for word in re.findall(r"[a-zA-Z0-9_.\-/]+", text) if len(word) >= 3}
