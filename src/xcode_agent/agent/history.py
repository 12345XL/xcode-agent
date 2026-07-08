from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, cast

from xcode_agent.agent.semantic_compact import build_semantic_message_summary
from xcode_agent.context.tokens import (
    estimate_message_tokens,
    estimate_text_tokens,
    truncate_text_to_tokens,
)
from xcode_agent.llm.messages import LLMMessage


@dataclass
class MessageHistory:
    run_id: str
    messages: list[LLMMessage] = field(default_factory=list)
    max_messages: int | None = 400
    max_message_chars: int | None = None
    max_tokens: int | None = None
    microcompact_at: float = 0.70
    keep_recent_messages: int = 12
    compacted_messages: int = 0

    def add_system(self, content: str, **metadata: Any) -> None:
        self._append("system", content, metadata)

    def add_user(self, content: str, **metadata: Any) -> None:
        self._append("user", content, metadata)

    def add_assistant(self, content: str, **metadata: Any) -> None:
        self._append("assistant", content, metadata)

    def add_tool(self, content: str, **metadata: Any) -> None:
        self._append("tool", content, metadata)

    def to_llm_messages(self) -> list[LLMMessage]:
        self._compact_if_needed()
        return list(self.messages)

    def token_usage(self) -> int:
        return estimate_message_tokens(self.messages)

    def usage_report(self) -> dict[str, int | float | None]:
        used = self.token_usage()
        percentage = round(used / self.max_tokens * 100, 1) if self.max_tokens else None
        return {
            "used_tokens": used,
            "max_tokens": self.max_tokens,
            "percentage": percentage,
            "messages": len(self.messages),
            "compacted_messages": self.compacted_messages,
        }

    def summarize(self, max_chars: int = 6000) -> str:
        chunks = [f"{message.role}: {message.content}" for message in self.messages]
        summary = "\n\n".join(chunks)
        if len(summary) <= max_chars:
            return summary
        return summary[:max_chars] + "\n...[trimmed]"

    def _append(
        self,
        role: Literal["system", "user", "assistant", "tool"],
        content: str,
        metadata: dict[str, Any],
    ) -> None:
        trimmed = self._trim(content)
        self.messages.append(LLMMessage(role=cast(Any, role), content=trimmed, metadata=metadata))
        if self.max_messages is not None and len(self.messages) > self.max_messages:
            overflow = len(self.messages) - self.max_messages
            self.messages = self.messages[overflow:]
            self.compacted_messages += overflow

    def _trim(self, content: str) -> str:
        if self.max_message_chars is not None and len(content) > self.max_message_chars:
            return content[: self.max_message_chars] + "\n...[trimmed]"
        if self.max_tokens is not None:
            per_message_limit = max(4_000, int(self.max_tokens * 0.25))
            return truncate_text_to_tokens(content, per_message_limit)
        return content

    def _compact_if_needed(self) -> None:
        if self.max_tokens is None or not self.messages:
            return
        usage = self.token_usage()
        if usage >= int(self.max_tokens * self.microcompact_at):
            self._microcompact_tool_results()
            usage = self.token_usage()
        if usage <= self.max_tokens:
            return
        self._compact_old_history()
        self._trim_oversized_system_context()
        self._drop_old_messages_to_budget()

    def _microcompact_tool_results(self) -> None:
        cutoff = max(0, len(self.messages) - self.keep_recent_messages)
        compacted: list[LLMMessage] = []
        changed = 0
        for index, message in enumerate(self.messages):
            if (
                index >= cutoff
                or message.role != "tool"
                or estimate_text_tokens(message.content) <= 512
            ):
                compacted.append(message)
                continue
            preview = truncate_text_to_tokens(
                message.content,
                512,
                suffix="\n...[old tool result compacted]",
            )
            compacted.append(
                LLMMessage(role=message.role, content=preview, metadata=message.metadata)
            )
            changed += 1
        self.messages = compacted
        self.compacted_messages += changed

    def _compact_old_history(self) -> None:
        systems = [message for message in self.messages if message.role == "system"]
        non_system = [message for message in self.messages if message.role != "system"]
        if len(non_system) <= self.keep_recent_messages:
            return
        recent_start = max(0, len(non_system) - self.keep_recent_messages)
        while recent_start > 0 and non_system[recent_start].role == "tool":
            recent_start -= 1
        old = non_system[:recent_start]
        recent = non_system[recent_start:]
        summary_budget = (
            max(400, min(2_000, int(self.max_tokens * 0.50)))
            if self.max_tokens
            else 2_000
        )
        previous_summary = "\n\n".join(
            message.content
            for message in old
            if message.metadata.get("compacted") and message.content.strip()
        )
        summary = build_semantic_message_summary(
            old,
            max_tokens=summary_budget,
            previous_summary=previous_summary,
        )
        self.messages = [
            *systems,
            LLMMessage(
                role="user",
                content=summary,
                metadata={"compacted": True, "compact_kind": "semantic"},
            ),
            *recent,
        ]
        self.compacted_messages += len(old)
        self._trim_recent_messages_to_budget()

    def _trim_oversized_system_context(self) -> None:
        if self.max_tokens is None or self.token_usage() <= self.max_tokens:
            return
        non_system_tokens = estimate_message_tokens(
            message for message in self.messages if message.role != "system"
        )
        system_floor = self._minimum_content_tokens("system")
        available = max(system_floor, self.max_tokens - non_system_tokens - 64)
        system_messages = [message for message in self.messages if message.role == "system"]
        if not system_messages:
            return
        per_system = max(system_floor, available // len(system_messages))
        self.messages = [
            LLMMessage(
                role=message.role,
                content=truncate_text_to_tokens(message.content, per_system),
                metadata=message.metadata,
            )
            if message.role == "system"
            else message
            for message in self.messages
        ]

    def _trim_recent_messages_to_budget(self) -> None:
        if self.max_tokens is None or self.token_usage() <= self.max_tokens:
            return
        compacted_index = next(
            (
                index
                for index, message in enumerate(self.messages)
                if message.metadata.get("compacted")
            ),
            None,
        )
        if compacted_index is not None:
            protected_tokens = estimate_message_tokens(
                message for index, message in enumerate(self.messages) if index != compacted_index
            )
            available = max(
                self._minimum_content_tokens("user"),
                self.max_tokens - protected_tokens - 64,
            )
            compacted = self.messages[compacted_index]
            self.messages[compacted_index] = LLMMessage(
                role=compacted.role,
                content=truncate_text_to_tokens(compacted.content, available),
                metadata=compacted.metadata,
            )
        if self.token_usage() <= self.max_tokens:
            return
        for index in range(len(self.messages) - 1, -1, -1):
            message = self.messages[index]
            if message.role == "system":
                continue
            current_tokens = estimate_text_tokens(message.content)
            floor = self._minimum_content_tokens(message.role)
            if current_tokens <= floor:
                continue
            overflow = self.token_usage() - self.max_tokens
            target = max(floor, current_tokens - overflow - 64)
            self.messages[index] = LLMMessage(
                role=message.role,
                content=truncate_text_to_tokens(message.content, target),
                metadata=message.metadata,
            )
            if self.token_usage() <= self.max_tokens:
                return

    def _drop_old_messages_to_budget(self) -> None:
        if self.max_tokens is None or self.token_usage() <= self.max_tokens:
            return
        while self.token_usage() > self.max_tokens:
            removable_indices = [
                index
                for index, message in enumerate(self.messages)
                if message.role != "system"
            ]
            if len(removable_indices) <= 1:
                break
            del self.messages[removable_indices[0]]
            self.compacted_messages += 1
        if self.token_usage() <= self.max_tokens:
            return
        for index, message in enumerate(self.messages):
            current_tokens = estimate_text_tokens(message.content)
            if current_tokens <= 1:
                continue
            other_tokens = estimate_message_tokens(
                other for other_index, other in enumerate(self.messages) if other_index != index
            )
            available = max(1, self.max_tokens - other_tokens - 16)
            self.messages[index] = LLMMessage(
                role=message.role,
                content=truncate_text_to_tokens(message.content, available),
                metadata=message.metadata,
            )
            if self.token_usage() <= self.max_tokens:
                return

    def _minimum_content_tokens(self, role: str) -> int:
        if self.max_tokens is None:
            return 1_000 if role == "system" else 128
        if role == "system":
            return min(1_000, max(32, self.max_tokens // 20))
        return min(128, max(16, self.max_tokens // 40))
