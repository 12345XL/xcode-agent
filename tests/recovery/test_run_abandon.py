import json

from xcode_agent.cli import main
from xcode_agent.editing.audit import PatchAuditStore, PatchRecord
from xcode_agent.recovery import RunStateStore

from .test_interrupted_run_status import _create_interrupted_run


def test_run_abandon_marks_state_without_deleting_audit(tmp_path, capsys):
    run_id = _create_interrupted_run(tmp_path)
    PatchAuditStore(tmp_path).append(
        PatchRecord.create(
            patch_id="patch_1",
            turn_id="turn_1",
            command_name="patch.apply",
            workspace_root=str(tmp_path),
            relative_path="example.py",
            operation="apply",
            status="ok",
            before_sha256="before",
            after_sha256="after",
            before_mtime_ns=1,
            after_mtime_ns=2,
        )
    )

    main(["run", "abandon", run_id, "--root", str(tmp_path)])
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert RunStateStore(tmp_path).require(run_id).status == "abandoned"
    assert PatchAuditStore(tmp_path).read_all()
