import json
import zipfile

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_state_export_redacts_secrets(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    secret_path = workspace.layout.state_dir / "secret.json"
    secret_path.write_text(
        json.dumps({"api_key": "sk-secret1234567890", "ok": True}),
        encoding="utf-8",
    )
    output_path = tmp_path / "state.zip"

    main(["state", "export", "--root", str(tmp_path), "--output", str(output_path)])
    output = json.loads(capsys.readouterr().out)

    with zipfile.ZipFile(output_path) as archive:
        exported = archive.read("secret.json").decode("utf-8")

    assert output["ok"] is True
    assert "sk-secret" not in exported
    assert "[REDACTED]" in exported
