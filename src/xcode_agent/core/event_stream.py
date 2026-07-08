from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .events import EventLevel, RuntimeEvent
from .ids import RuntimeIds


class EventStream:
    """Append-only JSONL event stream."""

    def __init__(self, path: Path, runtime_ids: RuntimeIds | None = None) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.runtime_ids = runtime_ids or RuntimeIds.fresh()

    def emit(
        self,
        event_type: str,
        payload: dict[str, Any] | None = None,
        level: EventLevel = "info",
        turn_id: str | None = None,
        tool_call_id: str | None = None,
    ) -> RuntimeEvent:
        event = RuntimeEvent(
            event_type=event_type,
            payload=payload or {},
            level=level,
            session_id=self.runtime_ids.session_id,
            trace_id=self.runtime_ids.trace_id,
            turn_id=turn_id,
            tool_call_id=tool_call_id,
            agent_id=self.runtime_ids.agent_id,
        )
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
        return event

    def read_all(self) -> list[RuntimeEvent]:
        if not self.path.exists():
            return []
        events: list[RuntimeEvent] = []
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                events.append(RuntimeEvent.from_dict(json.loads(line)))
        return events

    def __iter__(self) -> Iterable[RuntimeEvent]:
        return iter(self.read_all())
