from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"


def test_readme_exists():
    assert README.is_file()


def test_readme_contains_open_source_mvp_sections():
    text = README.read_text(encoding="utf-8")

    required_headings = [
        "# xcode-agent",
        "## Install",
        "## Quickstart",
        "## Explicit Offline Test Mode",
        "## Running With A Real Model",
        "## Approval And Patch Review",
        "## Examples",
        "## Safety Model",
        "## Architecture Overview",
        "## Roadmap",
        "## Contributing",
        "## License",
    ]
    for heading in required_headings:
        assert heading in text


def test_readme_contains_required_mvp_terms():
    text = README.read_text(encoding="utf-8").lower()

    required_terms = [
        "open source mvp",
        "phase f",
        "install",
        "quickstart",
        "fake profile",
        "real model",
        "approval",
        "patch flow",
        "security",
        "examples",
        "roadmap",
        "contributing",
        "license",
    ]
    for term in required_terms:
        assert term in text


def test_readme_contains_current_cli_commands():
    text = README.read_text(encoding="utf-8")

    required_commands = [
        "python -m pip install -e .[dev]",
        "xcode-agent --version",
        "xcode-agent init .",
        "xcode-agent doctor --strict --root .",
        "xcode-agent config --root . validate",
        "xcode-agent model --root . check fake",
        "--model fake",
        "export OPENAI_API_KEY=...",
        "xcode-agent model --root . check default",
        "--model default",
        "xcode-agent patch --root . review <patch-id>",
        "xcode-agent approval --root . approve <approval-id> --apply",
        "python -m pytest -q tests/examples",
        "python -m compileall -q src tests",
        "python -m pytest -q",
        "python -m ruff check .",
    ]
    for command in required_commands:
        assert command in text


def test_readme_links_to_public_readiness_docs_and_examples():
    text = README.read_text(encoding="utf-8")

    required_links = [
        "[examples](examples/)",
        "[docs/security_model.md](docs/security_model.md)",
        "[docs/release_checklist.md](docs/release_checklist.md)",
        "[LICENSE](LICENSE)",
    ]
    for link in required_links:
        assert link in text


def test_readme_declares_phase_f_non_goals():
    text = README.read_text(encoding="utf-8")

    non_goals = [
        "Multi-agent orchestration",
        "Sub-agents or teammate mechanisms",
        "Public remote API",
        "Full Web UI, TUI, or Desktop UI",
        "Plugin marketplace",
        "Commercial SaaS features",
        "Automatic internet search",
    ]
    for phrase in non_goals:
        assert phrase in text
