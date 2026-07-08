import json
from datetime import UTC, datetime, timedelta

from xcode_agent.cli import main
from xcode_agent.locks import LockRecord, LockStore
from xcode_agent.locks.workspace_lock import WORKSPACE_WRITE_LOCK
from xcode_agent.workspace.workspace import Workspace


def test_stale_lock_release_writes_audit(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    store = LockStore(tmp_path)
    stale = LockRecord(
        lock_id="lock_stale",
        lock_type=WORKSPACE_WRITE_LOCK,
        workspace_root=str(tmp_path),
        owner_pid=None,
        owner_run_id="run_old",
        created_at=(datetime.now(UTC) - timedelta(hours=2)).isoformat(),
        expires_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat(),
    )
    store.locks_dir.mkdir(parents=True, exist_ok=True)
    store.path_for_type(WORKSPACE_WRITE_LOCK).write_text(
        json.dumps(stale.to_dict()),
        encoding="utf-8",
    )

    main(["lock", "release", "--root", str(tmp_path), "--stale"])
    capsys.readouterr()

    audit = (workspace.layout.audit_dir / "lock_records.jsonl").read_text(encoding="utf-8")
    assert "lock.released" in audit
    assert "run_old" in audit
