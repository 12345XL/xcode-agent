from pathlib import Path


def test_concurrency_model_doc_describes_locks_and_read_only_commands():
    text = (Path(__file__).resolve().parents[2] / "docs" / "concurrency_model.md").read_text(
        encoding="utf-8"
    )

    for keyword in [
        "workspace.write.lock",
        "patch.apply.lock",
        "approval.decision.lock",
        "read-only commands",
        "patch conflict detection",
    ]:
        assert keyword in text
