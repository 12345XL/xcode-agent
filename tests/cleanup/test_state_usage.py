import json

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_state_usage_reports_counts_and_bytes(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    (workspace.layout.traces_dir / "trace_1.jsonl").write_text('{"ok": true}\n', encoding="utf-8")

    main(["state", "usage", "--root", str(tmp_path)])
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert output["content"]["categories"]["traces"]["count"] == 1
    assert output["content"]["total_bytes"] > 0
