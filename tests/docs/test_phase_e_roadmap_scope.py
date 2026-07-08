from pathlib import Path

ROADMAP = Path("docs/08_roadmap.md")


def test_phase_e_roadmap_declares_advanced_platform_scope():
    text = ROADMAP.read_text(encoding="utf-8")

    assert "## Phase E: Advanced Platform" in text
    assert "Phase E v1 is the Advanced Platform layer" in text
    assert "Platform API v1 local-only" in text
    assert "Trace Explorer CLI" in text


def test_phase_e_roadmap_excludes_future_platform_expansion():
    text = ROADMAP.read_text(encoding="utf-8")

    assert "Phase E v1 does not include:" in text
    assert "multi-agent orchestration" in text
    assert "sub-agent or teammate mechanisms" in text
    assert "public API" in text
    assert "full Web UI, TUI, or Desktop UI" in text
    assert "full Docker orchestration" in text
    assert "plugin marketplace" in text
    assert "automatic internet search" in text
    assert "multi-provider platform expansion as a required Phase E deliverable" in text


def test_roadmap_declares_phase_f_productization_and_phase_g_hardening():
    text = ROADMAP.read_text(encoding="utf-8")

    assert "## Phase F: Open Source MVP Productization" in text
    assert "Phase F is the Open Source MVP productization layer" in text
    assert "Full Phase F product integration acceptance coverage" in text
    assert "## Phase G: Commercial-lite Hardening" in text
    assert "Phase G is the local commercial-lite hardening layer" in text
    assert "Phase H remains the future candidate" in text
    assert "requires explicit user confirmation" in text
