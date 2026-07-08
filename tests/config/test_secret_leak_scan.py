import json

from xcode_agent.cli import main


def test_fake_secret_does_not_leak_from_config_or_model_cli(tmp_path, capsys, monkeypatch):
    secret = "sk-test-phase-f-secret-should-not-leak"
    monkeypatch.setenv("OPENAI_API_KEY", secret)

    main(["config", "--root", str(tmp_path), "show"])
    config_output = capsys.readouterr().out
    main(["model", "--root", str(tmp_path), "check", "default"])
    model_output = capsys.readouterr().out

    assert secret not in config_output
    assert secret not in model_output
    assert json.loads(model_output)["content"]["live"] is False
    assert not (tmp_path / ".xcode").exists()
