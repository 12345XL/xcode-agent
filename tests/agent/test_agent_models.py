from xcode_agent.agent import (
    AgentAction,
    AgentRun,
    AgentRunResult,
    AgentStatus,
    AgentTask,
    can_transition,
    is_terminal_status,
)


def test_agent_task_and_run_ids_are_serializable(tmp_path):
    task = AgentTask.create("Inspect workspace", workspace=tmp_path)
    run = AgentRun.start(task.task_id)

    task_data = task.to_dict()
    run_data = run.to_dict()

    assert task.task_id.startswith("task_")
    assert run.run_id.startswith("run_")
    assert task_data["workspace"] == str(tmp_path.resolve())
    assert run_data["status"] == AgentStatus.INITIALIZING.value


def test_agent_action_helpers():
    action = AgentAction.call_tool("workspace.info", {}, rationale="Inspect first")
    finish = AgentAction.finish("Done")

    assert action.action_id.startswith("act_")
    assert action.command_name == "workspace.info"
    assert finish.final_message() == "Done"


def test_agent_status_machine_terminal_states():
    assert can_transition(AgentStatus.IDLE, AgentStatus.INITIALIZING)
    assert not can_transition(AgentStatus.COMPLETED, AgentStatus.THINKING)
    assert is_terminal_status(AgentStatus.COMPLETED)
    assert is_terminal_status(AgentStatus.MAX_STEPS_EXCEEDED)


def test_agent_run_result_to_dict():
    result = AgentRunResult(
        run_id="run_test",
        task_id="task_test",
        status="ok",
        final_message="Done",
        steps=[],
        metadata={"step_count": 0},
    )

    assert result.to_dict()["metadata"]["step_count"] == 0
