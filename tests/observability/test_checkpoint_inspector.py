from xcode_agent.agent import AgentRuntime
from xcode_agent.llm import FakeLLMClient
from xcode_agent.observability import CheckpointInspector
from xcode_agent.workspace.workspace import Workspace


def test_checkpoint_inspector_reads_latest_checkpoint(tmp_path):
    Workspace.init(tmp_path)
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}'])
    )
    result = runtime.run("Inspect", workspace=tmp_path)

    checkpoint = CheckpointInspector(tmp_path).inspect_latest(result.run_id)

    assert checkpoint["run_id"] == result.run_id

