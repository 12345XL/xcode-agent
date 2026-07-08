import json

from xcode_agent.cli import main


def test_model_list_cli_shows_builtin_profiles(tmp_path, capsys):
    main(["model", "--root", str(tmp_path), "list"])

    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert {"default", "fake"}.issubset({profile["name"] for profile in output["content"]})


def test_model_check_default_does_not_access_network_and_redacts_secret(
    tmp_path, capsys, monkeypatch
):
    secret = "sk-test-phase-f-secret-should-not-leak"
    monkeypatch.setenv("OPENAI_API_KEY", secret)

    main(["model", "--root", str(tmp_path), "check", "default"])

    raw = capsys.readouterr().out
    output = json.loads(raw)
    assert output["ok"] is True
    assert output["content"]["api_key_present"] is True
    assert output["content"]["live"] is False
    assert secret not in raw


def test_model_check_missing_key_returns_dotted_error(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    class EmptySecretResolver:
        def resolve_api_key(self, profile):
            return None

    monkeypatch.setattr("xcode_agent.cli.SecretResolver", EmptySecretResolver)

    main(["model", "--root", str(tmp_path), "check", "default"])

    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is False
    assert output["metadata"]["error_code"] == "llm.api_key_missing"


def test_agent_run_can_select_fake_model_profile(tmp_path, capsys):
    main(
        [
            "agent",
            "run",
            "Inspect workspace",
            "--root",
            str(tmp_path),
            "--model",
            "fake",
            "--fake-response",
            '{"type":"finish","final_message":"Done."}',
        ]
    )

    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "ok"
    assert output["final_message"] == "Done."
