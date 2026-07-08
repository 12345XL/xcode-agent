from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.ids import RuntimeIds


def test_event_stream_emit_and_read(tmp_path):
    ids = RuntimeIds.fresh()
    stream = EventStream(tmp_path / "trace.jsonl", runtime_ids=ids)
    event = stream.emit("tool.started", {"tool": "FileRead"})

    assert event.event_type == "tool.started"
    assert event.session_id == ids.session_id

    events = stream.read_all()
    assert len(events) == 1
    assert events[0].payload["tool"] == "FileRead"
