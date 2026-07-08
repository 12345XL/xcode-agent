from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKLIST = ROOT / "docs" / "release_checklist.md"
CHANGELOG = ROOT / "CHANGELOG.md"


def test_release_checklist_exists():
    assert CHECKLIST.is_file()


def test_release_checklist_covers_required_release_gates():
    text = CHECKLIST.read_text(encoding="utf-8")

    required_phrases = [
        "pyproject.toml",
        "src/xcode_agent/__init__.py",
        "CHANGELOG.md",
        "python -m compileall -q src tests",
        "python -m pytest -q",
        "python -m ruff check .",
        "xcode-agent --version",
        "xcode-agent init",
        "xcode-agent doctor --strict",
        "xcode-agent model --root <temp-workspace> check fake",
        "xcode-agent agent run",
        "xcode-agent patch",
        "xcode-agent approval",
        "python -m pytest -q tests/examples",
        "README quickstart",
        "docs/security_model.md",
        "Create and push the release tag",
    ]
    for phrase in required_phrases:
        assert phrase in text


def test_changelog_exists_and_mentions_phase_f_release_quality():
    text = CHANGELOG.read_text(encoding="utf-8")

    assert "# Changelog" in text
    assert "## 0.1.0" in text
    assert "CI workflow" in text
    assert "release checklist" in text
