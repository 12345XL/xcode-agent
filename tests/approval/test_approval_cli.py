import json

from xcode_agent.cli import main

from .helpers import create_patch


def _review_patch(tmp_path, capsys) -> str:
    _target, patch_id = create_patch(tmp_path)
    main(["patch", "--root", str(tmp_path), "review", patch_id])
    return json.loads(capsys.readouterr().out)["content"]["approval"]["approval_id"]


def test_approval_show_and_deny_cli(tmp_path, capsys):
    approval_id = _review_patch(tmp_path, capsys)

    main(["approval", "--root", str(tmp_path), "show", approval_id])
    shown = json.loads(capsys.readouterr().out)
    main(["approval", "--root", str(tmp_path), "deny", approval_id, "--reason", "no"])
    denied = json.loads(capsys.readouterr().out)
    main(["approval", "--root", str(tmp_path), "list"])
    pending = json.loads(capsys.readouterr().out)
    main(["approval", "--root", str(tmp_path), "list", "--all"])
    all_items = json.loads(capsys.readouterr().out)
    main(["approval", "--root", str(tmp_path), "approve", approval_id, "--apply"])
    approve_after_deny = json.loads(capsys.readouterr().out)

    assert shown["ok"] is True
    assert shown["content"]["approval"]["approval_id"] == approval_id
    assert shown["content"]["patch_review"]["diff"]
    assert denied["ok"] is True
    assert denied["content"]["approval"]["status"] == "denied"
    assert pending["content"]["approvals"] == []
    assert all_items["content"]["approvals"][0]["status"] == "denied"
    assert approve_after_deny["ok"] is False
    assert approve_after_deny["metadata"]["error_code"] == "approval.already_denied"


def test_approval_show_missing_id_returns_dotted_error(tmp_path, capsys):
    main(["approval", "--root", str(tmp_path), "show", "appr_missing"])

    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is False
    assert output["metadata"]["error_code"] == "approval.not_found"
