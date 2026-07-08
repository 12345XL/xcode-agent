from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from xcode_agent.events.event import Event
from xcode_agent.events.sinks import EventSink, NullEventSink


class EventBus:
    def __init__(self, sinks: Iterable[EventSink] | None = None) -> None:
        self._sinks = list(sinks) if sinks is not None else [NullEventSink()]

    def emit(
        self,
        event_type: str,
        *,
        turn_id: str,
        source: str,
        payload: dict[str, Any] | None = None,
    ) -> Event:
        if not turn_id:
            raise ValueError("Phase B events must include turn_id")
        event = Event(
            turn_id=turn_id,
            type=event_type,
            source=source,
            payload=payload or {},
        )
        for sink in self._sinks:
            sink.handle(event)
        return event
