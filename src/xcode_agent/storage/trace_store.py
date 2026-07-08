from __future__ import annotations

from pathlib import Path

from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.ids import RuntimeIds


class TraceStore:
    def __init__(self, traces_dir: Path) -> None:
        self.traces_dir = traces_dir
        self.traces_dir.mkdir(parents=True, exist_ok=True)

    def open_stream(self, runtime_ids: RuntimeIds | None = None) -> EventStream:
        ids = runtime_ids or RuntimeIds.fresh()
        stream = EventStream(self.traces_dir / f"{ids.trace_id}.jsonl", runtime_ids=ids)
        stream.emit("trace.created", {"trace_id": ids.trace_id, "session_id": ids.session_id})
        return stream
