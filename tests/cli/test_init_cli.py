import json

import xcode_agent.commands.doctor as doctor_module
from xcode_agent.cli import main


def test_init_cli_creates_templates_and_outputs_next_steps(tmp_path, capsys):
    main(["init", str(tmp_path)])

    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert (tmp_path / "XCODE.md").exists()
    assert (tmp_path / ".xcode-agent" / "config.toml").exists()
    assert (tmp_path / ".xcode-agent" / "models.toml").exists()
    assert "xcode-agent model check default" in output["content"]["next_steps"]


def test_init_cli_force_backs_up_custom_file(tmp_path, capsys):
    xcode = tmp_path / "XCODE.md"
    xcode.write_text("custom guidance\n", encoding="utf-8")

    main(["init", str(tmp_path), "--force"])

    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert (tmp_path / "XCODE.md.bak").read_text(encoding="utf-8") == "custom guidance\n"


def test_doctor_strict_checks_first_run_requirements(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(
        doctor_module.shutil,
        "which",
        lambda name: "git" if name == "git" else None,
    )

    main(["init", str(tmp_path)])
    capsys.readouterr()
    main(["doctor", "--strict", "--root", str(tmp_path)])

    output = json.loads(capsys.readouterr().out)

    assert output["status"] == "ok"
    assert output["strict"]["python"]["ok"] is True
    assert output["strict"]["pytest"]["ok"] is True
    assert output["strict"]["ruff"]["ok"] is True
    assert output["strict"]["git"]["ok"] is True
    assert output["strict"]["model_profile"]["ok"] is True
    assert output["strict"]["model_profile"]["selected"] == "default"


def test_doctor_strict_reports_missing_model_profile_before_init(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(
        doctor_module.shutil,
        "which",
        lambda name: "git" if name == "git" else None,
    )

    main(["doctor", "--strict", "--root", str(tmp_path)])

    output = json.loads(capsys.readouterr().out)

    assert output["status"] == "failed"
    assert output["strict"]["model_profile"]["ok"] is False
