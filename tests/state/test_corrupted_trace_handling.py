from xcode_agent.state import StateDoctor
from xcode_agent.workspace.workspace import Workspace


def test_corrupted_trace_is_reported_without_crash(tmp_path):
    workspace = Workspace.init(tmp_path)
    (workspace.layout.traces_dir / "trace_1.jsonl").write_text("{bad\n", encoding="utf-8")

    report = StateDoctor(tmp_path).check()

    assert report["status"] == "FAIL"
    assert report["problems"][0]["problem_type"] == "corrupted_trace"
