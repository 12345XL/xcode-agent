from xcode_agent.agent import AgentAction, AgentCheckpoint, AgentStatus, CheckpointStore


def test_checkpoint_store_saves_and_loads_latest(tmp_path):
    store = CheckpointStore(tmp_path)
    first = AgentCheckpoint.create(
        run_id="run_test",
        task_id="task_test",
        step_index=1,
        status=AgentStatus.CHECKPOINTING,
        message_history_summary="step 1",
        last_action=AgentAction.call_tool("workspace.info"),
    )
    second = AgentCheckpoint.create(
        run_id="run_test",
        task_id="task_test",
        step_index=2,
        status=AgentStatus.COMPLETED,
        message_history_summary="done",
    )

    first_path = store.save(first)
    second_path = store.save(second)
    latest = store.load_latest("run_test")

    assert first_path.exists()
    assert second_path.exists()
    assert latest is not None
    assert latest.step_index == 2
    assert latest.status == AgentStatus.COMPLETED
