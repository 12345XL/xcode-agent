import json

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_state_repair_dry_run_does_not_write_files(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    trace_path = workspace.layout.traces_dir / "trace_1.jsonl"
    trace_path.write_text('{"ok": true}\n{bad\n', encoding="utf-8")
    before = trace_path.read_text(encoding="utf-8")

    main(["state", "repair", "--root", str(tmp_path)])
    output = json.loads(capsys.readouterr().out)

    assert output["content"]["dry_run"] is True
    assert output["content"]["actions"][0]["dry_run"] is True
    assert trace_path.read_text(encoding="utf-8") == before
    assert not list(workspace.layout.traces_dir.glob("*.bak"))
