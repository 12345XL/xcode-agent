from pathlib import Path


def test_troubleshooting_doc_describes_diagnostics_and_secret_export():
    text = (Path(__file__).resolve().parents[2] / "docs" / "troubleshooting.md").read_text(
        encoding="utf-8"
    )

    for keyword in [
        "doctor",
        "state repair",
        "run resume",
        "lock status",
        "state export",
        "secrets",
    ]:
        assert keyword in text
