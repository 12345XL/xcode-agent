from xcode_agent.agent import AgentRuntime
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.editing import PatchAuditStore
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.llm import FakeLLMClient
from xcode_agent.workspace.workspace import Workspace


def test_agent_patch_flow_uses_phase_b_patch_commands(tmp_path):
    Workspace.init(tmp_path)
    target = tmp_path / "hello.txt"
    target.write_text("old\n", encoding="utf-8")
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    sink = TestEventSink()
    llm = FakeLLMClient(
        [
            (
                '{"type":"call_tool","command_name":"patch.create",'
                '"args":{"path":"hello.txt","content":"new\\n"}}'
            ),
            (
                '{"type":"call_tool","command_name":"patch.preview",'
                '"args":{"patch_id":"$last_patch_id"}}'
            ),
            (
                '{"type":"call_tool","command_name":"patch.apply",'
                '"args":{"patch_id":"$last_patch_id"}}'
            ),
            '{"type":"call_tool","command_name":"run.pytest","args":{"paths":["tests"]}}',
            '{"type":"finish","final_message":"Patch flow completed."}',
        ]
    )
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus([sink])),
        max_steps=6,
    )

    result = runtime.run("Safely edit hello.txt", workspace=tmp_path)

    assert result.status == "ok"
    assert target.read_text(encoding="utf-8") == "new\n"
    command_names = [step.action.command_name for step in result.steps if step.action]
    assert command_names[:4] == ["patch.create", "patch.preview", "patch.apply", "run.pytest"]
    records = PatchAuditStore(tmp_path).read_all()
    assert records[-1].operation == "apply"
    assert "patch.created" in sink.event_types()
    assert "patch.applied" in sink.event_types()
    assert "agent.tool.observed" in sink.event_types()
    assert "run.pytest returned ok" in llm.requests[-1].messages[-1].content
