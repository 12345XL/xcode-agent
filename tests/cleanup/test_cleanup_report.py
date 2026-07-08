import json
import os
import time

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_cleanup_apply_writes_cleanup_report(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    trace = workspace.layout.traces_dir / "trace_1.jsonl"
    trace.write_text('{"ok": true}\n', encoding="utf-8")
    old = time.time() - 60 * 60 * 24 * 60
    os.utime(trace, (old, old))

    main(["state", "cleanup", "--root", str(tmp_path), "--older-than", "30d", "--apply"])
    output = json.loads(capsys.readouterr().out)

    reports = list((workspace.layout.state_dir / "cleanup").glob("cleanup-report-*.json"))
    assert output["content"]["deleted"]
    assert reports
