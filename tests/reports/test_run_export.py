import json

from xcode_agent.cli import main


def test_run_export_writes_json_and_markdown(tmp_path, capsys):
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
    json_output = tmp_path / "report.json"
    markdown_output = tmp_path / "report.md"

    main(["run", "export", run_id, "--root", str(tmp_path), "--output", str(json_output)])
    json_result = json.loads(capsys.readouterr().out)

    main(["run", "export", run_id, "--root", str(tmp_path), "--output", str(markdown_output)])
    markdown_result = json.loads(capsys.readouterr().out)

    assert json_result["ok"] is True
    assert markdown_result["ok"] is True
    assert json.loads(json_output.read_text(encoding="utf-8"))["run_id"] == run_id
    assert markdown_output.read_text(encoding="utf-8").startswith(f"# Run Report: {run_id}")
