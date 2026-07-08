from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from xcode_agent.core.event_stream import EventStream
from xcode_agent.events.event import Event


class EventSink(Protocol):
    def handle(self, event: Event) -> None:
        raise NotImplementedError


class NullEventSink:
    def handle(self, event: Event) -> None:
        return None


class TestEventSink:
    __test__ = False

    def __init__(self) -> None:
        self.events: list[Event] = []

    def handle(self, event: Event) -> None:
        self.events.append(event)

    def event_types(self) -> list[str]:
        return [event.type for event in self.events]


class EventStreamSink:
    def __init__(self, stream: EventStream) -> None:
        self.stream = stream

    def handle(self, event: Event) -> None:
        self.stream.emit(
            event.type,
            {
                "event_id": event.event_id,
                "source": event.source,
                **self._json_safe(event.payload),
            },
            turn_id=event.turn_id,
        )

    def _json_safe(self, value: Any) -> Any:
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, dict):
            return {key: self._json_safe(child) for key, child in value.items()}
        if isinstance(value, list | tuple):
            return [self._json_safe(child) for child in value]
        return value
