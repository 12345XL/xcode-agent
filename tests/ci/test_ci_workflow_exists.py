from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def test_ci_workflow_exists():
    assert WORKFLOW.is_file()


def test_ci_workflow_contains_required_validation_steps():
    text = WORKFLOW.read_text(encoding="utf-8")

    required_snippets = [
        "python -m compileall -q src tests",
        "python -m pytest -q",
        "python -m ruff check .",
        "python -m pip install -e \".[dev]\"",
        "importlib.metadata.version(\"xcode-agent\")",
        "xcode-agent --version",
        "xcode-agent init",
        "xcode-agent doctor --strict",
        "xcode-agent model --root \"$smoke_dir\" check fake",
        "--model fake",
        "xcode-agent approval --root \"$smoke_dir\" approve",
        "python -m pytest -q tests/examples",
    ]
    for snippet in required_snippets:
        assert snippet in text


def test_ci_workflow_uses_supported_python_matrix():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "python-version" in text
    assert '"3.12"' in text
    assert '"3.13"' in text
    assert '"3.11"' not in text


def test_ci_workflow_does_not_require_real_api_key():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "OPENAI_API_KEY: \"\"" in text
    assert "--live" not in text
