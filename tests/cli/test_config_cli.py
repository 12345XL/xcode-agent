import json

from xcode_agent.cli import main


def test_config_show_cli_outputs_effective_config(tmp_path, capsys):
    main(["config", "--root", str(tmp_path), "show"])

    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert output["content"]["platform"]["mode"] == "local"
    assert output["content"]["secrets"].startswith("resolved dynamically")


def test_config_validate_cli_reports_success(tmp_path, capsys):
    main(["config", "--root", str(tmp_path), "validate"])

    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert "model_profiles" in output["content"]


def test_config_validate_cli_reports_dotted_error(tmp_path, capsys):
    config_dir = tmp_path / ".xcode-agent"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text('mode = "unsupported"\n', encoding="utf-8")

    main(["config", "--root", str(tmp_path), "validate"])

    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is False
    assert output["metadata"]["error_code"] == "platform.config_invalid"
