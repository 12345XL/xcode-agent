from xcode_agent.state import StateDoctor
from xcode_agent.workspace.workspace import Workspace


def test_corrupted_checkpoint_is_reported_without_crash(tmp_path):
    workspace = Workspace.init(tmp_path)
    run_dir = workspace.layout.checkpoints_dir / "run_1"
    run_dir.mkdir()
    (run_dir / "checkpoint-0001.json").write_text("{bad\n", encoding="utf-8")

    report = StateDoctor(tmp_path).check()

    assert report["status"] == "FAIL"
    assert report["problems"][0]["problem_type"] == "corrupted_checkpoint"
