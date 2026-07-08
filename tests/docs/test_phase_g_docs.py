from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_phase_g_docs_cover_core_keywords():
    text = "\n".join(
        [
            (ROOT / "README.md").read_text(encoding="utf-8"),
            (ROOT / "docs" / "operational_playbook.md").read_text(encoding="utf-8"),
            (ROOT / "docs" / "08_roadmap.md").read_text(encoding="utf-8"),
        ]
    )

    for keyword in [
        "run report",
        "state doctor",
        "state repair",
        "patch apply lock",
        "workspace write lock",
        "secrets redaction",
        "Phase G non-goals",
        "Phase H",
        "Multi-agent",
        "Sub-agent",
    ]:
        assert keyword.lower() in text.lower()
