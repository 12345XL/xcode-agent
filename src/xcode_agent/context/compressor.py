from __future__ import annotations

from xcode_agent.context.budget import ContextBudget
from xcode_agent.context.models_v2 import ContextBudgetReport, ContextItem
from xcode_agent.context.tokens import estimate_text_tokens, truncate_text_to_tokens


class ContextCompressor:
    def compress(
        self,
        items: list[ContextItem],
        *,
        budget: ContextBudget,
    ) -> tuple[str, list[ContextItem], ContextBudgetReport]:
        selected: list[ContextItem] = []
        dropped: list[str] = []
        truncated: list[str] = []
        sections: list[str] = []
        used = 0

        for item in items:
            section = self._format_item(item)
            section_size = budget.count(section)
            remaining = budget.limit - used
            if remaining <= 0:
                dropped.append(item.item_id)
                continue
            if section_size <= remaining:
                selected.append(item)
                sections.append(section)
                used += section_size
                continue
            if item.metadata.get("sticky") or remaining >= 400:
                if budget.max_tokens is not None:
                    truncated_section = truncate_text_to_tokens(section, remaining)
                else:
                    truncated_section = section[: max(0, remaining - 15)] + "\n...[trimmed]"
                truncated_item = item.with_content(
                    self._content_from_section(truncated_section),
                    truncated=True,
                )
                selected.append(truncated_item)
                sections.append(truncated_section)
                used += budget.count(truncated_section)
                truncated.append(item.item_id)
            else:
                dropped.append(item.item_id)

        content = "\n\n".join(sections)
        report = ContextBudgetReport(
            max_chars=budget.max_chars,
            used_chars=len(content),
            max_tokens=budget.max_tokens,
            used_tokens=estimate_text_tokens(content) if budget.max_tokens is not None else None,
            dropped_items=dropped,
            truncated_items=truncated,
            metadata={
                "selected_items": len(selected),
                "candidate_items": len(items),
                "model_window_tokens": budget.model_window_tokens,
                "safe_input_tokens": budget.safe_input_tokens,
                "max_output_tokens": budget.max_output_tokens,
                "reasoning_reserve_tokens": budget.reasoning_reserve_tokens,
                "summary_reserve_tokens": budget.summary_reserve_tokens,
                "compact_buffer_tokens": budget.compact_buffer_tokens,
                "provider_error_margin_tokens": budget.provider_error_margin_tokens,
                "context_fraction": budget.context_fraction,
            },
        )
        return content, selected, report

    def _format_item(self, item: ContextItem) -> str:
        lines = [
            f"## {item.title}",
            f"source: {item.source}",
            f"relevance: {item.relevance_score:.1f}",
        ]
        if item.reason:
            lines.append(f"reason: {item.reason}")
        lines.append(item.content)
        return "\n".join(lines)

    def _content_from_section(self, section: str) -> str:
        parts = section.split("\n", 4)
        return parts[-1] if len(parts) == 5 else section
