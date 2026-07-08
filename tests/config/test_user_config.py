from xcode_agent.config import ProductConfigLoader


def test_user_config_is_lower_priority_than_workspace_config(tmp_path):
    user_dir = tmp_path / "user-config"
    user_dir.mkdir()
    user_config = user_dir / "config.toml"
    user_config.write_text(
        """
model_profile = "user-model"
[api]
port = 1111
""".strip(),
        encoding="utf-8",
    )
    workspace_config_dir = tmp_path / "workspace" / ".xcode-agent"
    workspace_config_dir.mkdir(parents=True)
    workspace_config = workspace_config_dir / "config.toml"
    workspace_config.write_text(
        """
model_profile = "workspace-model"
[api]
port = 2222
""".strip(),
        encoding="utf-8",
    )

    config = ProductConfigLoader(
        tmp_path / "workspace",
        user_config_dir=user_dir,
    ).load_platform_config()

    assert config.model_profile == "workspace-model"
    assert config.api["port"] == 2222


def test_cli_overrides_have_highest_priority(tmp_path):
    workspace_config_dir = tmp_path / ".xcode-agent"
    workspace_config_dir.mkdir()
    (workspace_config_dir / "config.toml").write_text(
        'model_profile = "workspace-model"\n',
        encoding="utf-8",
    )

    config = ProductConfigLoader(tmp_path).load_platform_config(
        cli_overrides={"model_profile": "cli-model"}
    )

    assert config.model_profile == "cli-model"


def test_web_search_config_uses_workspace_override(tmp_path):
    user_dir = tmp_path / "user-config"
    user_dir.mkdir()
    (user_dir / "config.toml").write_text(
        """
[web.search]
provider = "brave"
api_key_env = "USER_BRAVE_KEY"
""".strip(),
        encoding="utf-8",
    )
    workspace_config_dir = tmp_path / "workspace" / ".xcode-agent"
    workspace_config_dir.mkdir(parents=True)
    (workspace_config_dir / "config.toml").write_text(
        """
[web.search]
provider = "tavily"
api_key_env = "WORKSPACE_TAVILY_KEY"
""".strip(),
        encoding="utf-8",
    )

    config = ProductConfigLoader(
        tmp_path / "workspace",
        user_config_dir=user_dir,
    ).load_web_search_config()

    assert config.provider == "tavily"
    assert config.api_key_env == "WORKSPACE_TAVILY_KEY"


def test_web_search_config_provider_change_resets_default_key_env(tmp_path):
    user_dir = tmp_path / "user-config"
    user_dir.mkdir()
    (user_dir / "config.toml").write_text(
        """
[web.search]
provider = "brave"
api_key_env = "USER_BRAVE_KEY"
""".strip(),
        encoding="utf-8",
    )
    workspace_config_dir = tmp_path / "workspace" / ".xcode-agent"
    workspace_config_dir.mkdir(parents=True)
    (workspace_config_dir / "config.toml").write_text(
        """
[web.search]
provider = "tavily"
""".strip(),
        encoding="utf-8",
    )

    config = ProductConfigLoader(
        tmp_path / "workspace",
        user_config_dir=user_dir,
    ).load_web_search_config()

    assert config.provider == "tavily"
    assert config.api_key_env == "TAVILY_API_KEY"
