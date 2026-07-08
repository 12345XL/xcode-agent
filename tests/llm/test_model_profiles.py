import pytest

from xcode_agent.llm import ModelProfile, ModelProfileStore, load_model_profiles
from xcode_agent.llm.errors import LLMConfigurationError


def test_model_profile_defaults_are_safe():
    profile = ModelProfile.default()

    assert profile.name == "default"
    assert profile.provider == "openai-compatible"
    assert profile.base_url == "https://api.openai.com/v1"
    assert profile.api_key_env == "OPENAI_API_KEY"
    assert profile.max_retries == 2
    assert profile.context_window_tokens == 1_047_576
    assert profile.max_output_tokens == 32_768
    assert profile.provider_error_margin_tokens == 10_000
    assert profile.to_dict()["api_key"] == "<redacted>"


def test_model_profiles_load_from_workspace_models_toml(tmp_path):
    config_dir = tmp_path / ".xcode-agent"
    config_dir.mkdir()
    models_path = config_dir / "models.toml"
    models_path.write_text(
        """
[models.local]
provider = "openai-compatible"
model = "test-model"
base_url = "https://example.test/v1"
api_key_env = "EXAMPLE_API_KEY"
timeout_seconds = 12
max_retries = 1
temperature = 0.4
context_window_tokens = 1000000
max_output_tokens = 32768
provider_error_margin_tokens = 10000
""".strip(),
        encoding="utf-8",
    )

    profiles = load_model_profiles(models_path)
    store_profile = ModelProfileStore(tmp_path).require("local")

    assert profiles["local"].model == "test-model"
    assert store_profile.base_url == "https://example.test/v1"
    assert store_profile.timeout_seconds == 12
    assert store_profile.context_window_tokens == 1_000_000
    assert store_profile.max_output_tokens == 32_768
    assert store_profile.usable_input_tokens == 924_232


def test_model_profile_rejects_unknown_provider():
    with pytest.raises(LLMConfigurationError) as exc:
        ModelProfile.from_mapping("bad", {"provider": "other", "model": "x"})

    assert exc.value.error_code == "llm.provider_not_configured"


def test_fake_profile_uses_fake_context_defaults_without_explicit_window():
    profile = ModelProfile.from_mapping("fake", {"provider": "fake", "model": "fake"})

    assert profile.context_window_tokens == 16_000
    assert profile.usable_input_tokens == 16_000
