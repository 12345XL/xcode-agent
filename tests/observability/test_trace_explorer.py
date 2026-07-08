from xcode_agent.observability import TraceExplorer
from xcode_agent.storage.trace_store import TraceStore
from xcode_agent.workspace.workspace import Workspace


def test_trace_explorer_lists_and_shows_traces(tmp_path):
    workspace = Workspace.init(tmp_path)
    stream = TraceStore(workspace.layout.traces_dir).open_stream()
    stream.emit("agent.run.started", {"run_id": "run_1"})

    explorer = TraceExplorer(tmp_path)
    traces = explorer.list_traces()
    events = explorer.show(traces[0]["trace_id"])

    assert traces
    assert events[0]["event_type"] == "trace.created"
    assert events[1]["event_type"] == "agent.run.started"


def test_trace_explorer_accepts_run_id_alias(tmp_path):
    workspace = Workspace.init(tmp_path)
    stream = TraceStore(workspace.layout.traces_dir).open_stream()
    stream.emit("agent.run.started", {"run_id": "run_1"}, turn_id="run_1")

    explorer = TraceExplorer(tmp_path)
    events = explorer.show("run_1")

    assert events[1]["event_type"] == "agent.run.started"
