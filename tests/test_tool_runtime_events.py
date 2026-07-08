from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.runtime_types import ToolCall
from xcode_agent.storage.trace_store import TraceStore
from xcode_agent.tools import default_tool_registry
from xcode_agent.tools.base import ToolContext
from xcode_agent.tools.runtime import ToolRuntime
from xcode_agent.workspace.workspace import Workspace


def test_tool_events_include_turn_id_and_tool_call_id(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    ws = Workspace.init(tmp_path)
    stream = EventStream(ws.layout.traces_dir / "events.jsonl")
    runtime = ToolRuntime(
        default_tool_registry(),
        event_stream=stream,
        context=ToolContext(workspace=ws),
    )
    call = ToolCall(
        name="FileRead",
        arguments={"path": "README.md"},
        tool_call_id="toolcall_1",
        turn_id="turn_1",
    )

    result = runtime.run(call)

    assert result.ok is True
    events = [event for event in stream.read_all() if event.event_type.startswith("tool.")]
    assert events
    assert all(event.tool_call_id == "toolcall_1" for event in events)
    assert all(event.turn_id == "turn_1" for event in events)


def test_trace_store_records_trace_created(tmp_path):
    stream = TraceStore(tmp_path).open_stream()

    events = stream.read_all()

    assert events[0].event_type == "trace.created"
    assert events[0].trace_id == stream.runtime_ids.trace_id
