import json

from xcode_agent.agent import AgentRuntime
from xcode_agent.cli import main
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus, EventStreamSink
from xcode_agent.llm import FakeLLMClient
from xcode_agent.storage.trace_store import TraceStore
from xcode_agent.workspace.workspace import Workspace


def test_trace_and_checkpoint_cli(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    stream = TraceStore(workspace.layout.traces_dir).open_stream()
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}']),
        session_runtime=SessionRuntime(
            default_command_registry(),
            event_bus=EventBus([EventStreamSink(stream)]),
        ),
    )
    result = runtime.run("Inspect", workspace=tmp_path)

    main(["trace", "--root", str(tmp_path), "list"])
    trace_list = json.loads(capsys.readouterr().out)
    trace_id = trace_list["content"][0]["trace_id"]
    main(["trace", "--root", str(tmp_path), "timeline", trace_id])
    timeline = json.loads(capsys.readouterr().out)
    main(["trace", "--root", str(tmp_path), "timeline", result.run_id])
    run_timeline = json.loads(capsys.readouterr().out)
    main(["checkpoint", "--root", str(tmp_path), "inspect", result.run_id])
    checkpoint = json.loads(capsys.readouterr().out)

    assert timeline["ok"] is True
    assert run_timeline["ok"] is True
    assert checkpoint["content"]["run_id"] == result.run_id
