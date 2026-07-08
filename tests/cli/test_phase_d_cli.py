import json

from xcode_agent.cli import main

PLAN_RESPONSE = json.dumps(
    {
        "goal": "Inspect safely",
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


def test_agent_plan_cli_outputs_plan_and_skills(tmp_path, capsys):
    main(
        [
            "agent",
            "plan",
            "Fix pytest failure",
            "--root",
            str(tmp_path),
            "--model",
            "fake",
            "--fake-response",
            PLAN_RESPONSE,
        ]
    )
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert output["content"]["plan"]["plan_id"].startswith("plan_")
    assert output["content"]["plan"]["steps"]
    assert [skill["name"] for skill in output["content"]["selected_skills"]]


def test_agent_skills_cli_lists_and_shows_builtin_skills(capsys):
    main(["agent", "skills"])
    list_output = json.loads(capsys.readouterr().out)
    main(["agent", "skills", "show", "pytest_fix"])
    show_output = json.loads(capsys.readouterr().out)

    assert list_output["ok"] is True
    assert "pytest_fix" in {skill["name"] for skill in list_output["content"]}
    assert show_output["ok"] is True
    assert show_output["content"]["name"] == "pytest_fix"


def test_agent_run_plan_cli_uses_planned_runtime(tmp_path, capsys):
    (tmp_path / "XCODE.md").write_text("Use patch flow.", encoding="utf-8")

    main(
        [
            "agent",
            "run",
            "Inspect workspace",
            "--root",
            str(tmp_path),
            "--plan",
            "--fake-response",
            PLAN_RESPONSE,
            "--fake-response",
            '{"type":"finish","final_message":"Done."}',
        ]
    )
    output = json.loads(capsys.readouterr().out)

    assert output["status"] == "ok"
    assert output["metadata"]["plan_id"]
    assert output["metadata"]["context_bundle_id"]
