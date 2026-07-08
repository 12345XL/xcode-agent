import json

from xcode_agent.cli import main
from xcode_agent.editing.audit import PatchAuditStore

from .helpers import create_patch


def test_approval_approve_apply_conflict_does_not_write_workspace(tmp_path, capsys):
    target, patch_id = create_patch(tmp_path)
    main(["patch", "--root", str(tmp_path), "review", patch_id])
    approval_id = json.loads(capsys.readouterr().out)["content"]["approval"]["approval_id"]
    target.write_text("value = 3\n", encoding="utf-8")

    main(["approval", "--root", str(tmp_path), "approve", approval_id, "--apply"])
    response = json.loads(capsys.readouterr().out)

    assert response["ok"] is False
    assert response["metadata"]["error_code"] == "patch.conflict"
    assert target.read_text(encoding="utf-8") == "value = 3\n"
    assert any(
        record.patch_id == patch_id
        and record.operation == "apply"
        and record.status == "error"
        and record.error_code == "patch.conflict"
        for record in PatchAuditStore(tmp_path).read_all()
    )
