import json

from xcode_agent.cli import main
from xcode_agent.locks import LockStore
from xcode_agent.locks.workspace_lock import WORKSPACE_WRITE_LOCK
from xcode_agent.workspace.workspace import Workspace


def test_doctor_locks_redacts_secret_metadata(tmp_path, capsys):
    Workspace.init(tmp_path)
    LockStore(tmp_path).acquire(
        WORKSPACE_WRITE_LOCK,
        owner_run_id="run_1",
        metadata={"Authorization": "Bearer secret-token-value"},
    )

    main(["doctor", "--root", str(tmp_path), "--locks", "--json"])
    output_text = capsys.readouterr().out
    output = json.loads(output_text)

    assert "secret-token-value" not in output_text
    assert output["diagnostics"]["locks"]["locks"][0]["metadata"]["Authorization"] == "[REDACTED]"
