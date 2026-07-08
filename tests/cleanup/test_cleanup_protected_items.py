import json
import os
import time

from xcode_agent.agent import AgentCheckpoint, AgentRun, AgentStatus, AgentTask, CheckpointStore
from xcode_agent.cli import main
from xcode_agent.recovery import RunStateStore
from xcode_agent.workspace.workspace import Workspace


def test_cleanup_does_not_delete_interrupted_run_checkpoint(tmp_path, capsys):
    Workspace.init(tmp_path)
    task = AgentTask.create("Resume me", workspace=tmp_path)
    run = AgentRun.start(task.task_id)
    RunStateStore(tmp_path).start_run(run, task)
    checkpoint = AgentCheckpoint.create(
        run_id=run.run_id,
        task_id=task.task_id,
        step_index=1,
        status=AgentStatus.CHECKPOINTING,
        message_history_summary="summary",
    )
    path = CheckpointStore(tmp_path).save(checkpoint)
    RunStateStore(tmp_path).finish_run(run.run_id, status="interrupted", step_count=1)
    old = time.time() - 60 * 60 * 24 * 60
    os.utime(path, (old, old))

    main(["state", "cleanup", "--root", str(tmp_path), "--older-than", "30d", "--apply"])
    output = json.loads(capsys.readouterr().out)

    assert output["content"]["protected_count"] == 1
    assert path.exists()
