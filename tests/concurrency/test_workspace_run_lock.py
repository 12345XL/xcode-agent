import json

from xcode_agent.cli import main
from xcode_agent.locks import LockStore
from xcode_agent.locks.workspace_lock import WORKSPACE_WRITE_LOCK
from xcode_agent.workspace.workspace import Workspace


def test_workspace_write_lock_blocks_second_write_capable_run(tmp_path, capsys):
    Workspace.init(tmp_path)
    LockStore(tmp_path).acquire(WORKSPACE_WRITE_LOCK, owner_run_id="run_existing")

    main(
        [
            "agent",
            "run",
            "Inspect workspace",
            "--root",
            str(tmp_path),
            "--fake-response",
            '{"type":"finish","final_message":"Done."}',
        ]
    )
    output = json.loads(capsys.readouterr().out)

    assert output["status"] == "error"
    assert output["metadata"]["error_code"] == "lock.already_held"
