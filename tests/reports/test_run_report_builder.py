import json

from xcode_agent.cli import main
from xcode_agent.reports import RunReportBuilder


def test_run_report_builder_uses_run_state_trace_and_checkpoint(tmp_path, capsys):
    main(
        [
            "agent",
            "run",
            "Inspect workspace",
            "--root",
            str(tmp_path),
            "--fake-response",
            '{"type":"finish","final_message":"Done."}',
        ]
    )
    run_output = json.loads(capsys.readouterr().out)

    report = RunReportBuilder(tmp_path).build(run_output["run_id"]).to_dict()

    assert report["run_id"] == run_output["run_id"]
    assert report["status"] == "completed"
    assert report["task"] == "Inspect workspace"
    assert report["trace_refs"]
    assert report["checkpoint_refs"]
    assert report["secret_redaction_status"] == "redacted"


def test_run_report_builder_tolerates_missing_state(tmp_path):
    report = RunReportBuilder(tmp_path).build("run_missing").to_dict()

    assert report["run_id"] == "run_missing"
    assert report["status"] == "unknown"
    assert report["metadata"]["missing_state"] is True
