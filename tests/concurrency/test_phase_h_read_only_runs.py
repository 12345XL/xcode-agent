from xcode_agent.agent import AgentRuntime
from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus
from xcode_agent.llm import FakeLLMClient
from xcode_agent.locks import LockStore
from xcode_agent.locks.workspace_lock import WORKSPACE_WRITE_LOCK
from xcode_agent.workspace.workspace import Workspace


def test_read_only_agent_run_does_not_require_workspace_write_lock(tmp_path):
    Workspace.init(tmp_path)
    LockStore(tmp_path).acquire(WORKSPACE_WRITE_LOCK, owner_run_id="run_existing")
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}']),
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus()),
    )

    result = runtime.run("Inspect workspace", workspace=tmp_path, execution_mode="read_only")

    assert result.status == "ok"
    assert result.metadata["execution_mode"] == "read_only"


def test_read_only_agent_run_hides_patch_commands_from_model(tmp_path):
    Workspace.init(tmp_path)
    llm = FakeLLMClient(['{"type":"finish","final_message":"Done."}'])
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus()),
    )

    runtime.run("Inspect workspace", workspace=tmp_path, execution_mode="read_only")

    tool_names = {
        tool["function"]["name"]
        for tool in llm.requests[0].tools
        if isinstance(tool.get("function"), dict)
    }
    assert "patch__create" not in tool_names
    assert "patch__apply" not in tool_names
    assert "patch__rollback" not in tool_names
