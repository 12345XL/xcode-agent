from xcode_agent.config import ProductConfigLoader
from xcode_agent.llm import ModelProfile, SecretResolver


def test_config_show_redacts_secret_fields(tmp_path, monkeypatch):
    secret = "sk-test-phase-f-secret-should-not-leak"
    monkeypatch.setenv("OPENAI_API_KEY", secret)

    shown = ProductConfigLoader(tmp_path).show()

    assert secret not in str(shown)
    default = next(profile for profile in shown["model_profiles"] if profile["name"] == "default")
    assert default["api_key"] == "<redacted>"


def test_secrets_do_not_participate_in_config_merge(monkeypatch):
    secret = "sk-test-phase-f-secret-should-not-leak"
    monkeypatch.setenv("OPENAI_API_KEY", secret)

    profile = ModelProfile.default()
    key = SecretResolver().resolve_api_key(profile)

    assert key == secret
    assert "api_key" not in profile.to_dict(redact=False) or profile.to_dict()["api_key"] != secret


def test_web_search_config_show_redacts_secret_fields(tmp_path, monkeypatch):
    secret = "tvly-test-secret-should-not-leak"
    monkeypatch.setenv("TAVILY_API_KEY", secret)
    config_dir = tmp_path / ".xcode-agent"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        """
[web.search]
provider = "tavily"
api_key_env = "TAVILY_API_KEY"
""".strip(),
        encoding="utf-8",
    )

    shown = ProductConfigLoader(tmp_path).show()

    assert secret not in str(shown)
    assert shown["web_search"]["provider"] == "tavily"
    assert shown["web_search"]["api_key"] == "<redacted>"
