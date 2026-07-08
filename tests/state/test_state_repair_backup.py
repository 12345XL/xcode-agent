import json

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_state_repair_apply_writes_backup_before_repair(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    trace_path = workspace.layout.traces_dir / "trace_1.jsonl"
    trace_path.write_text('{"ok": true}\n{bad\n', encoding="utf-8")

    main(["state", "repair", "--root", str(tmp_path), "--apply"])
    output = json.loads(capsys.readouterr().out)

    backups = list(workspace.layout.traces_dir.glob("trace_1.jsonl.*.bak"))
    assert output["content"]["dry_run"] is False
    assert backups
    assert "{bad" not in trace_path.read_text(encoding="utf-8")
