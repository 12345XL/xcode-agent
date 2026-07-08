from pathlib import Path


def test_recovery_doc_describes_interrupted_resume_and_abandon():
    text = (Path(__file__).resolve().parents[2] / "docs" / "recovery.md").read_text(
        encoding="utf-8"
    )

    for keyword in ["interrupted run", "resume", "abandon", "pending approvals", "stale"]:
        assert keyword in text
