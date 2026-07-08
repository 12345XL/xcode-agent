import json

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_doctor_usage_includes_state_disk_usage(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    (workspace.layout.traces_dir / "trace_1.jsonl").write_text('{"ok": true}\n', encoding="utf-8")

    main(["doctor", "--root", str(tmp_path), "--usage", "--json"])
    output = json.loads(capsys.readouterr().out)

    usage = output["diagnostics"]["usage"]
    assert usage["categories"]["traces"]["count"] == 1
    assert usage["total_bytes"] > 0
