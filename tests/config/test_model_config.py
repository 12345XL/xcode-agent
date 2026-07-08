from xcode_agent.config import ProductConfigLoader


def test_workspace_models_toml_overrides_workspace_config_model_profile(tmp_path):
    config_dir = tmp_path / ".xcode-agent"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        """
[models.default]
provider = "openai-compatible"
model = "from-config"
base_url = "https://config.example/v1"
api_key_env = "CONFIG_API_KEY"
""".strip(),
        encoding="utf-8",
    )
    (config_dir / "models.toml").write_text(
        """
[models.default]
provider = "openai-compatible"
model = "from-models"
base_url = "https://models.example/v1"
api_key_env = "MODELS_API_KEY"
""".strip(),
        encoding="utf-8",
    )

    profile = ProductConfigLoader(tmp_path).require_model_profile("default")

    assert profile.model == "from-models"
    assert profile.api_key_env == "MODELS_API_KEY"


def test_product_config_validate_checks_selected_model_profile(tmp_path):
    config_dir = tmp_path / ".xcode-agent"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        """
model_profile = "local"
[models.local]
provider = "fake"
model = "fake"
""".strip(),
        encoding="utf-8",
    )

    result = ProductConfigLoader(tmp_path).validate()

    assert result["platform"]["model_profile"] == "local"
    assert "local" in {profile["name"] for profile in result["model_profiles"]}
