from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SECURITY_MODEL = ROOT / "docs" / "security_model.md"


def test_security_model_doc_exists():
    assert SECURITY_MODEL.is_file()


def test_security_model_covers_required_components():
    text = SECURITY_MODEL.read_text(encoding="utf-8")

    required_phrases = [
        "local-first",
        "workspace trust boundary",
        "PathGuard",
        "workspace boundary",
        "SessionRuntime",
        "PermissionPipeline",
        "Patch Flow",
        "ApprovalPolicy",
        "SandboxRunner",
        "Platform API",
        "local-only",
        "External Tools Policy",
        "secrets",
        "known limitations",
    ]
    for phrase in required_phrases:
        assert phrase in text


def test_security_model_states_hard_safety_rules():
    text = SECURITY_MODEL.read_text(encoding="utf-8")

    required_phrases = [
        "should not directly modify project files",
        "patch.create -> patch.preview -> approval -> patch.apply",
        "patch.apply` checks the base snapshot hash and mtime",
        "approval approve --apply` delegates to `SessionRuntime`",
        "The approval CLI is not a direct file writer",
        "host defaults to `127.0.0.1`",
        "API keys are read from environment variables",
        "not written into",
        "Trace Explorer is read-only",
        "EvalRunner",
        "must not directly edit source files",
        "model check` is offline by default",
    ]
    for phrase in required_phrases:
        assert phrase in text


def test_security_model_declares_phase_f_non_goals():
    text = SECURITY_MODEL.read_text(encoding="utf-8")

    non_goals = [
        "multi-agent orchestration",
        "sub-agent or teammate mechanisms",
        "public remote API",
        "full Web UI, TUI, or Desktop UI",
        "plugin marketplace",
        "automatic internet search",
    ]
    for phrase in non_goals:
        assert phrase in text
