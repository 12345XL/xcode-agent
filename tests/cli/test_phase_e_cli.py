import json

from xcode_agent.cli import main

PLAN_RESPONSE = json.dumps(
    {
        "goal": "Inspect",
        "steps": [
            {
                "kind": "inspect",
                "description": "Inspect the workspace",
                "suggested_tools": [],
                "required_context": [],
                "success_criteria": ["workspace inspected"],
            }
        ],
    }
)


def test_workspace_manager_cli_register_list_inspect_cleanup(tmp_path, capsys):
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    project = tmp_path / "project"
    project.mkdir()

    main(["workspace", "register", str(project), "--root", str(registry_root)])
    registered = json.loads(capsys.readouterr().out)
    workspace_id = registered["content"]["workspace_id"]
    main(["workspace", "list", "--root", str(registry_root)])
    listed = json.loads(capsys.readouterr().out)
    main(["workspace", "inspect", workspace_id, "--root", str(registry_root)])
    inspected = json.loads(capsys.readouterr().out)
    main(["workspace", "cleanup", workspace_id, "--root", str(registry_root), "--dry-run"])
    cleanup = json.loads(capsys.readouterr().out)

    assert listed["ok"] is True
    assert inspected["content"]["workspace_id"] == workspace_id
    assert cleanup["content"]["dry_run"] is True


def test_eval_cli_run_and_report(tmp_path, capsys):
    suite = tmp_path / "suite.json"
    suite.write_text(
        json.dumps(
            {
                "name": "smoke",
                "cases": [
                    {
                        "name": "inspect",
                        "task": "Inspect",
                        "assertions": ["final_status_ok", "plan_created"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    main(
        [
            "eval",
            "--root",
            str(tmp_path),
            "run",
            str(suite),
            "--model",
            "fake",
            "--fake-response",
            PLAN_RESPONSE,
            "--fake-response",
            '{"type":"finish","final_message":"Done."}',
        ]
    )
    run_output = json.loads(capsys.readouterr().out)
    main(["eval", "--root", str(tmp_path), "report", run_output["content"]["eval_run_id"]])
    report_output = json.loads(capsys.readouterr().out)

    assert run_output["ok"] is True
    assert report_output["ok"] is True
