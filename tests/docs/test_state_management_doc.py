from pathlib import Path


def test_state_management_doc_describes_doctor_repair_export():
    text = (Path(__file__).resolve().parents[2] / "docs" / "state_management.md").read_text(
        encoding="utf-8"
    )

    for keyword in ["state doctor", "state repair", "corrupted state", "dry-run", "state export"]:
        assert keyword in text
