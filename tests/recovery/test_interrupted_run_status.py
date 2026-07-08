import json

from xcode_agent.agent import AgentCheckpoint, AgentRun, AgentStatus, AgentTask, CheckpointStore
from xcode_agent.cli import main
from xcode_agent.recovery import RunStateStore
from xcode_agent.workspace.workspace import Workspace


def test_interrupted_run_can_be_listed_and_status_shows_checkpoint(tmp_path, capsys):
    run_id = _create_interrupted_run(tmp_path)

    main(["run", "list", "--root", str(tmp_path), "--status", "interrupted"])
    listed = json.loads(capsys.readouterr().out)

    main(["run", "status", run_id, "--root", str(tmp_path)])
    status = json.loads(capsys.readouterr().out)

    assert listed["content"]["runs"][0]["run_id"] == run_id
    assert status["content"]["status"] == "interrupted"
    assert status["content"]["last_checkpoint"]["run_id"] == run_id
    assert status["content"]["resumable"] is True


def _create_interrupted_run(tmp_path, *, pending_patch_ids=None):
    Workspace.init(tmp_path)
    task = AgentTask.create("Resume me", workspace=tmp_path)
    run = AgentRun.start(task.task_id)
    RunStateStore(tmp_path).start_run(run, task, model_profile="fake")
    checkpoint = AgentCheckpoint.create(
        run_id=run.run_id,
        task_id=task.task_id,
        step_index=1,
        status=AgentStatus.CHECKPOINTING,
        message_history_summary="summary",
        open_patch_ids=pending_patch_ids or [],
    )
    checkpoint_path = CheckpointStore(tmp_path).save(checkpoint)
    RunStateStore(tmp_path).finish_run(
        run.run_id,
        status="interrupted",
        step_count=1,
        latest_checkpoint_path=checkpoint_path,
        pending_patch_ids=pending_patch_ids or [],
    )
    return run.run_id
