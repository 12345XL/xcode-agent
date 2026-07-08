import json

from xcode_agent.cli import main

from .test_interrupted_run_status import _create_interrupted_run


def test_run_resume_starts_safe_recovery_run(tmp_path, capsys):
    run_id = _create_interrupted_run(tmp_path)

    main(["run", "resume", run_id, "--root", str(tmp_path)])
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert output["resumed"] is True
    assert output["content"]["original_run_id"] == run_id
    assert output["content"]["resumed_run_id"].startswith("run_")
