import json

from xcode_agent.cli import main
from xcode_agent.locks import LockStore
from xcode_agent.locks.workspace_lock import WORKSPACE_WRITE_LOCK
from xcode_agent.workspace.workspace import Workspace


def test_lock_status_cli_lists_locks(tmp_path, capsys):
    Workspace.init(tmp_path)
    record = LockStore(tmp_path).acquire(WORKSPACE_WRITE_LOCK, owner_run_id="run_1")

    main(["lock", "status", "--root", str(tmp_path), "--json"])
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert output["content"]["locks"][0]["lock_id"] == record.lock_id
    assert output["content"]["locks"][0]["lock_type"] == WORKSPACE_WRITE_LOCK
