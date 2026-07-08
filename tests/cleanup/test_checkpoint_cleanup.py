import json
import os
import time

from xcode_agent.agent import AgentCheckpoint, AgentStatus, CheckpointStore
from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_checkpoint_cleanup_apply_deletes_eligible_checkpoint(tmp_path, capsys):
    Workspace.init(tmp_path)
    checkpoint = AgentCheckpoint.create(
        run_id="run_old",
        task_id="task_1",
        step_index=1,
        status=AgentStatus.COMPLETED,
        message_history_summary="summary",
    )
    path = CheckpointStore(tmp_path).save(checkpoint)
    old = time.time() - 60 * 60 * 24 * 60
    os.utime(path, (old, old))

    main(
        [
            "checkpoint",
            "--root",
            str(tmp_path),
            "cleanup",
            "--older-than",
            "30d",
            "--apply",
        ]
    )
    output = json.loads(capsys.readouterr().out)

    assert output["content"]["deleted"]
    assert not path.exists()
