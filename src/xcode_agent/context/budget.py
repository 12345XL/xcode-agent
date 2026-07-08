from __future__ import annotations

from dataclasses import dataclass

from xcode_agent.context.tokens import estimate_text_tokens, truncate_text_to_tokens


@dataclass(frozen=True)
class ContextBudget:
    max_chars: int = 80_000
    max_file_chars: int = 20_000
    max_tool_result_chars: int = 12_000
    max_tokens: int | None = None
    max_file_tokens: int | None = None
    max_tool_result_tokens: int | None = None
    model_window_tokens: int | None = None
    max_output_tokens: int = 0
    reasoning_reserve_tokens: int = 0
    summary_reserve_tokens: int = 0
    compact_buffer_tokens: int = 0
    provider_error_margin_tokens: int = 0
    safe_input_tokens: int | None = None
    context_fraction: float | None = None

    @classmethod
    def for_model(
        cls,
        *,
        context_window_tokens: int,
        max_output_tokens: int | None = None,
        reasoning_reserve_tokens: int = 0,
        summary_reserve_tokens: int = 20_000,
        compact_buffer_tokens: int = 13_000,
        provider_error_margin_tokens: int = 10_000,
        context_fraction: float = 0.55,
    ) -> ContextBudget:
        output_reserve = max_output_tokens or 0
        reserved = (
            output_reserve
            + reasoning_reserve_tokens
            + summary_reserve_tokens
            + compact_buffer_tokens
            + provider_error_margin_tokens
        )
        safe_input = max(8_000, context_window_tokens - reserved)
        context_tokens = min(safe_input, max(8_000, int(safe_input * context_fraction)))
        return cls(
            max_chars=context_tokens * 4,
            max_file_chars=min(context_tokens * 4, 1_000_000),
            max_tool_result_chars=min(context_tokens * 4, 240_000),
            max_tokens=context_tokens,
            max_file_tokens=min(context_tokens, 250_000),
            max_tool_result_tokens=min(context_tokens, 60_000),
            model_window_tokens=context_window_tokens,
            max_output_tokens=output_reserve,
            reasoning_reserve_tokens=reasoning_reserve_tokens,
            summary_reserve_tokens=summary_reserve_tokens,
            compact_buffer_tokens=compact_buffer_tokens,
            provider_error_margin_tokens=provider_error_margin_tokens,
            safe_input_tokens=safe_input,
            context_fraction=context_fraction,
        )

    def trim(self, text: str) -> str:
        if self.max_tokens is not None:
            return truncate_text_to_tokens(text, self.max_tokens)
        if len(text) <= self.max_chars:
            return text
        return text[: self.max_chars] + "\n...[trimmed]"

    def trim_file(self, text: str) -> str:
        if self.max_file_tokens is not None:
            return truncate_text_to_tokens(text, self.max_file_tokens)
        if len(text) <= self.max_file_chars:
            return text
        return text[: self.max_file_chars] + "\n...[trimmed]"

    def trim_tool_result(self, text: str) -> str:
        if self.max_tool_result_tokens is not None:
            return truncate_text_to_tokens(text, self.max_tool_result_tokens)
        if len(text) <= self.max_tool_result_chars:
            return text
        return text[: self.max_tool_result_chars] + "\n...[trimmed]"

    def count(self, text: str) -> int:
        return estimate_text_tokens(text) if self.max_tokens is not None else len(text)

    @property
    def limit(self) -> int:
        return self.max_tokens if self.max_tokens is not None else self.max_chars
