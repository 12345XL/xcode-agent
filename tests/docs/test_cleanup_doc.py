from pathlib import Path


def test_cleanup_doc_describes_retention_and_protected_items():
    text = (Path(__file__).resolve().parents[2] / "docs" / "cleanup_and_retention.md").read_text(
        encoding="utf-8"
    )

    for keyword in ["trace", "checkpoint", "retention", "dry-run", "pending approval"]:
        assert keyword in text
