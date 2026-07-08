from __future__ import annotations

from xcode_agent.observability.trace_explorer import TraceExplorer


class TimelineBuilder:
    def __init__(self, explorer: TraceExplorer) -> None:
        self.explorer = explorer

    def build(self, trace_id: str) -> list[dict[str, object]]:
        events = self.explorer.show(trace_id)
        events.sort(key=lambda event: str(event.get("timestamp", "")))
        return [
            {
                "timestamp": event.get("timestamp"),
                "event_type": event.get("event_type") or event.get("type"),
                "turn_id": event.get("turn_id"),
                "payload": event.get("payload", {}),
            }
            for event in events
        ]

