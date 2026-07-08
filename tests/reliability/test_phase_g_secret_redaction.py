import json
import zipfile

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_phase_g_secret_redaction_across_report_and_state_export(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    (workspace.layout.state_dir / "secret.json").write_text(
        json.dumps({"Authorization": "Bearer secret-token-value"}),
        encoding="utf-8",
    )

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
    report_text = capsys.readouterr().out
    assert "secret-token-value" not in report_text

    output = tmp_path / "state.zip"
    main(["state", "export", "--root", str(tmp_path), "--output", str(output)])
    capsys.readouterr()
    with zipfile.ZipFile(output) as archive:
        exported = "\n".join(archive.read(name).decode("utf-8") for name in archive.namelist())
    assert "secret-token-value" not in exported
    assert "[REDACTED]" in exported
