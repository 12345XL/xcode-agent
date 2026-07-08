import json
import os
import time

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_trace_cleanup_dry_run_does_not_delete(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    trace = workspace.layout.traces_dir / "trace_1.jsonl"
    trace.write_text('{"ok": true}\n', encoding="utf-8")
    old = time.time() - 60 * 60 * 24 * 60
    os.utime(trace, (old, old))

    main(["trace", "--root", str(tmp_path), "cleanup", "--older-than", "30d"])
    output = json.loads(capsys.readouterr().out)

    assert output["content"]["dry_run"] is True
    assert output["content"]["eligible_count"] == 1
    assert trace.exists()
