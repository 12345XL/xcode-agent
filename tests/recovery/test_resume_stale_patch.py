import json

from tests.approval.helpers import create_patch

from xcode_agent.cli import main

from .test_interrupted_run_status import _create_interrupted_run


def test_resume_blocks_stale_patch_without_applying(tmp_path, capsys):
    target, patch_id = create_patch(tmp_path)
    target.write_text("value = 99\n", encoding="utf-8")
    run_id = _create_interrupted_run(tmp_path, pending_patch_ids=[patch_id])

    main(["run", "resume", run_id, "--root", str(tmp_path)])
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is False
    assert output["metadata"]["error_code"] == "recovery.stale_patch"
    assert output["content"]["stale_patches"][0]["patch_id"] == patch_id
    assert target.read_text(encoding="utf-8") == "value = 99\n"
