import json

from xcode_agent.cli import main


def test_agent_cli_run_and_status(tmp_path, capsys):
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

    main(["agent", "status", run_output["run_id"], "--root", str(tmp_path)])
    status_output = json.loads(capsys.readouterr().out)

    assert run_output["status"] == "ok"
    assert run_output["final_message"] == "Done."
    assert status_output["ok"] is True
    assert status_output["content"]["run_id"] == run_output["run_id"]


def test_agent_cli_run_markdown_format_is_human_readable(tmp_path, capsys):
    main(
        [
            "agent",
            "run",
            "Inspect workspace",
            "--root",
            str(tmp_path),
            "--format",
            "markdown",
            "--fake-response",
            (
                '{"type":"finish","final_message":'
                '"Summary for D:\\\\\\\\u684c\\\\u9762\\\\\\\\Xcode."}'
            ),
        ]
    )

    output = capsys.readouterr().out

    assert "# Agent Run Report" in output
    assert "## 最终总结" in output
    assert "## 执行过程" in output
    assert "| 步骤 | 操作 | 结果 | 说明 |" in output
    assert "Summary for D:\\桌面\\Xcode." in output
    assert "\\u684c" not in output
    assert '"steps":' not in output
    assert "run_id" not in output
