import json

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_doctor_state_reports_corrupted_state_without_crash(tmp_path, capsys):
    workspace = Workspace.init(tmp_path)
    trace = workspace.layout.traces_dir / "trace_1.jsonl"
    trace.write_text("{bad\n", encoding="utf-8")

    main(["doctor", "--root", str(tmp_path), "--state", "--json"])
    output = json.loads(capsys.readouterr().out)

    assert output["status"] == "failed"
    assert output["diagnostics"]["state"]["status"] == "FAIL"
    assert output["diagnostics"]["state"]["problems"][0]["problem_type"] == "corrupted_trace"
