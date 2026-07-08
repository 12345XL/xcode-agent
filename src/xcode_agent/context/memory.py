from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from xcode_agent.context.models_v2 import ContextItem
from xcode_agent.core.ids import new_id


@dataclass(frozen=True)
class ContextMemoryItem:
    memory_id: str
    kind: str
    content: str
    source: str
    created_at: datetime
    relevance_hint: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        kind: str,
        content: str,
        source: str,
        relevance_hint: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ContextMemoryItem:
        return cls(
            memory_id=new_id("mem"),
            kind=kind,
            content=content,
            source=source,
            created_at=datetime.now(UTC),
            relevance_hint=relevance_hint,
            metadata=metadata or {},
        )

    def to_context_item(self) -> ContextItem:
        reason = "recent context memory"
        if self.relevance_hint:
            reason += f": {self.relevance_hint}"
        return ContextItem.create(
            source=f"memory:{self.source}",
            title=f"Memory: {self.kind}",
            content=self.content,
            reason=reason,
            metadata={
                "memory_id": self.memory_id,
                "kind": self.kind,
                "created_at": self.created_at.isoformat(),
                **self.metadata,
            },
        )


class ContextMemory:
    def __init__(self, items: list[ContextMemoryItem] | None = None) -> None:
        self._items = list(items or [])

    def add(self, item: ContextMemoryItem) -> None:
        self._items.append(item)

    def add_text(
        self,
        *,
        kind: str,
        content: str,
        source: str,
        relevance_hint: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ContextMemoryItem:
        item = ContextMemoryItem.create(
            kind=kind,
            content=content,
            source=source,
            relevance_hint=relevance_hint,
            metadata=metadata,
        )
        self.add(item)
        return item

    def list_recent(self, limit: int = 10) -> list[ContextMemoryItem]:
        if limit <= 0:
            return []
        return list(reversed(self._items[-limit:]))

    def search(self, query: str, limit: int = 10) -> list[ContextMemoryItem]:
        if limit <= 0:
            return []
        terms = [term.lower() for term in query.split() if term]
        if not terms:
            return self.list_recent(limit)
        matches: list[ContextMemoryItem] = []
        for item in self.list_recent(limit=len(self._items)):
            haystack = " ".join(
                [
                    item.kind,
                    item.content,
                    item.source,
                    item.relevance_hint or "",
                    " ".join(str(value) for value in item.metadata.values()),
                ]
            ).lower()
            if all(term in haystack for term in terms):
                matches.append(item)
            if len(matches) >= limit:
                break
        return matches

    def to_context_items(self, limit: int = 10) -> list[ContextItem]:
        return [item.to_context_item() for item in self.list_recent(limit)]
