import json

from xcode_agent.cli import main


def test_run_list_status_and_report_cli(tmp_path, capsys):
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

    main(["run", "list", "--root", str(tmp_path)])
    list_output = json.loads(capsys.readouterr().out)

    main(["run", "status", run_output["run_id"], "--root", str(tmp_path)])
    status_output = json.loads(capsys.readouterr().out)

    main(["run", "report", run_output["run_id"], "--root", str(tmp_path)])
    report_text = capsys.readouterr().out

    assert list_output["ok"] is True
    assert list_output["content"]["runs"][0]["run_id"] == run_output["run_id"]
    assert status_output["content"]["status"] == "completed"
    assert f"Run: {run_output['run_id']}" in report_text
    assert "Secret redaction: redacted" in report_text


def test_run_report_cli_outputs_json_and_markdown(tmp_path, capsys):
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
    run_id = json.loads(capsys.readouterr().out)["run_id"]

    main(["run", "report", run_id, "--root", str(tmp_path), "--format", "json"])
    json_report = json.loads(capsys.readouterr().out)

    main(["run", "report", run_id, "--root", str(tmp_path), "--format", "markdown"])
    markdown_report = capsys.readouterr().out

    assert json_report["run_id"] == run_id
    assert markdown_report.startswith(f"# Run Report: {run_id}")
