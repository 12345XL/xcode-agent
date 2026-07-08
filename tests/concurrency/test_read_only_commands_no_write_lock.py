import json

from xcode_agent.cli import main
from xcode_agent.locks import LockStore
from xcode_agent.locks.workspace_lock import WORKSPACE_WRITE_LOCK
from xcode_agent.workspace.workspace import Workspace


def test_read_only_run_list_does_not_require_workspace_write_lock(tmp_path, capsys):
    Workspace.init(tmp_path)
    LockStore(tmp_path).acquire(WORKSPACE_WRITE_LOCK, owner_run_id="run_existing")

    main(["run", "list", "--root", str(tmp_path)])
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
