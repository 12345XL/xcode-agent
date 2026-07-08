from xcode_agent.observability import TimelineBuilder, TraceExplorer
from xcode_agent.storage.trace_store import TraceStore
from xcode_agent.workspace.workspace import Workspace


def test_timeline_builder_orders_trace_events(tmp_path):
    workspace = Workspace.init(tmp_path)
    stream = TraceStore(workspace.layout.traces_dir).open_stream()
    stream.emit("planning.plan.generated", {"plan_id": "plan_1"})
    trace_id = stream.runtime_ids.trace_id

    timeline = TimelineBuilder(TraceExplorer(tmp_path)).build(trace_id)

    assert [item["event_type"] for item in timeline] == [
        "trace.created",
        "planning.plan.generated",
    ]

