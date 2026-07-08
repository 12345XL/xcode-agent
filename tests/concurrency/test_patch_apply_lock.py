import json

from tests.approval.helpers import create_patch

from xcode_agent.cli import main
from xcode_agent.locks import LockStore
from xcode_agent.locks.patch_lock import PATCH_APPLY_LOCK


def test_patch_apply_requires_apply_lock(tmp_path, capsys):
    _, patch_id = create_patch(tmp_path)
    LockStore(tmp_path).acquire(PATCH_APPLY_LOCK, owner_run_id="run_existing")

    main(["patch", "--root", str(tmp_path), "apply", patch_id])
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is False
    assert output["metadata"]["error_code"] == "lock.already_held"
