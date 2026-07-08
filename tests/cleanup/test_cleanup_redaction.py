import json
import os
import time

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_cleanup_output_redacts_secret_like_paths(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    reports_dir = workspace.layout.state_dir / "reports"
    reports_dir.mkdir()
    report = reports_dir / "sk-secret1234567890.json"
    report.write_text("{}", encoding="utf-8")
    old = time.time() - 60 * 60 * 24 * 60
    os.utime(report, (old, old))

    main(["state", "cleanup", "--root", str(tmp_path), "--older-than", "30d"])
    output_text = capsys.readouterr().out
    output = json.loads(output_text)

    assert output["content"]["eligible_count"] == 1
    assert "sk-secret1234567890" not in output_text
    assert "[REDACTED]" in output_text
