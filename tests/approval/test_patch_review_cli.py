import json

from xcode_agent.cli import main

from .helpers import create_patch


def test_patch_review_cli_creates_pending_approval_and_shows_diff(tmp_path, capsys):
    _target, patch_id = create_patch(tmp_path)

    main(["patch", "--root", str(tmp_path), "review", patch_id])
    review = json.loads(capsys.readouterr().out)
    approval_id = review["content"]["approval"]["approval_id"]
    main(["approval", "--root", str(tmp_path), "list"])
    listed = json.loads(capsys.readouterr().out)

    assert review["ok"] is True
    assert review["content"]["affected_files"] == ["example.py"]
    assert "-value = 1" in review["content"]["diff"]
    assert "+value = 2" in review["content"]["diff"]
    assert review["content"]["risk"]["approval_required"] is True
    assert review["content"]["approval"]["status"] == "pending"
    assert listed["content"]["approvals"][0]["approval_id"] == approval_id
    assert listed["content"]["approvals"][0]["status"] == "pending"


def test_patch_review_cli_reports_conflict_risk(tmp_path, capsys):
    target, patch_id = create_patch(tmp_path)
    target.write_text("value = 3\n", encoding="utf-8")

    main(["patch", "--root", str(tmp_path), "review", patch_id])
    review = json.loads(capsys.readouterr().out)

    assert review["ok"] is True
    assert review["content"]["snapshot"]["base_matches_current"] is False
    assert review["content"]["snapshot"]["conflict_risk"] == "base_changed"


def test_patch_review_cli_unknown_patch_returns_dotted_error(tmp_path, capsys):
    main(["patch", "--root", str(tmp_path), "review", "patch_missing"])

    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is False
    assert output["metadata"]["error_code"] == "patch.not_found"
