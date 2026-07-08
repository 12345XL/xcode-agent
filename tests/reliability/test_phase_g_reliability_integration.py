import json

from xcode_agent.cli import main
from xcode_agent.locks import LockStore
from xcode_agent.locks.workspace_lock import WORKSPACE_WRITE_LOCK

PLAN_RESPONSE = json.dumps(
    {
        "goal": "Inspect workspace and finish",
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


def test_phase_g_reliability_integration(tmp_path, capsys):
    main(["init", str(tmp_path)])
    assert json.loads(capsys.readouterr().out)["ok"] is True

    main(["model", "--root", str(tmp_path), "check", "fake"])
    assert json.loads(capsys.readouterr().out)["ok"] is True

    main(
        [
            "agent",
            "run",
            "Inspect workspace and finish.",
            "--plan",
            "--root",
            str(tmp_path),
            "--model",
            "fake",
            "--fake-response",
            PLAN_RESPONSE,
            "--fake-response",
            '{"type":"finish","final_message":"Done."}',
        ]
    )
    run = json.loads(capsys.readouterr().out)
    run_id = run["run_id"]
    assert run["status"] == "ok"

    target = tmp_path / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    content_file = tmp_path / "new_app.txt"
    content_file.write_text("value = 2\n", encoding="utf-8")
    main(
        [
            "patch",
            "--root",
            str(tmp_path),
            "create",
            "app.py",
            "--content-file",
            str(content_file),
        ]
    )
    patch_id = json.loads(capsys.readouterr().out)["content"]["patch_id"]
    main(["patch", "--root", str(tmp_path), "review", patch_id])
    approval_id = json.loads(capsys.readouterr().out)["content"]["approval"]["approval_id"]
    main(["approval", "--root", str(tmp_path), "approve", approval_id, "--apply"])
    approved = json.loads(capsys.readouterr().out)
    assert approved["ok"] is True
    assert target.read_text(encoding="utf-8") == "value = 2\n"

    main(["run", "report", run_id, "--root", str(tmp_path), "--format", "json"])
    report = json.loads(capsys.readouterr().out)
    assert report["run_id"] == run_id
    assert report["trace_refs"]

    bad_checkpoint = tmp_path / ".xcode" / "checkpoints" / "run_bad" / "checkpoint-0001.json"
    bad_checkpoint.parent.mkdir(parents=True)
    bad_checkpoint.write_text("{bad\n", encoding="utf-8")
    main(["state", "doctor", "--root", str(tmp_path), "--json"])
    doctor = json.loads(capsys.readouterr().out)
    assert doctor["content"]["status"] == "FAIL"

    before = bad_checkpoint.read_text(encoding="utf-8")
    main(["state", "repair", "--root", str(tmp_path)])
    repair = json.loads(capsys.readouterr().out)
    assert repair["content"]["dry_run"] is True
    assert bad_checkpoint.read_text(encoding="utf-8") == before

    lock = LockStore(tmp_path).acquire(WORKSPACE_WRITE_LOCK, owner_run_id="run_existing")
    main(
        [
            "agent",
            "run",
            "Second writer",
            "--root",
            str(tmp_path),
            "--fake-response",
            '{"type":"finish","final_message":"Done."}',
        ]
    )
    blocked = json.loads(capsys.readouterr().out)
    assert blocked["metadata"]["error_code"] == "lock.already_held"
    LockStore(tmp_path).release(lock.lock_id)

    main(["state", "cleanup", "--root", str(tmp_path), "--older-than", "30d"])
    cleanup = json.loads(capsys.readouterr().out)
    assert cleanup["content"]["dry_run"] is True

    main(["doctor", "--root", str(tmp_path), "--state", "--locks", "--usage", "--json"])
    product_doctor = json.loads(capsys.readouterr().out)
    assert {"state", "locks", "usage"}.issubset(product_doctor["diagnostics"])
