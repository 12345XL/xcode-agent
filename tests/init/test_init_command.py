from xcode_agent.config import ProductConfigLoader, ProductInitializer


def test_init_creates_first_run_templates(tmp_path):
    result = ProductInitializer(tmp_path).initialize()

    assert (tmp_path / "XCODE.md").exists()
    assert (tmp_path / ".xcode-agent" / "config.toml").exists()
    assert (tmp_path / ".xcode-agent" / "models.toml").exists()
    assert {file_result.status for file_result in result.files} == {"created"}
    assert "xcode-agent config validate" in result.next_steps

    validation = ProductConfigLoader(tmp_path).validate()
    profiles = {profile["name"]: profile for profile in validation["model_profiles"]}

    assert validation["platform"]["model_profile"] == "default"
    assert validation["web_search"]["provider"] == "brave"
    assert validation["web_search"]["api_key_env"] == "BRAVE_SEARCH_API_KEY"
    assert {"fake", "default"}.issubset(profiles)
    assert profiles["fake"]["api_key_env"] is None
    assert profiles["fake"]["api_key"] is None


def test_init_templates_do_not_persist_real_secret(tmp_path):
    secret = "sk-test-phase-f-secret-should-not-leak"

    ProductInitializer(tmp_path).initialize()

    joined = "\n".join(
        [
            (tmp_path / "XCODE.md").read_text(encoding="utf-8"),
            (tmp_path / ".xcode-agent" / "config.toml").read_text(encoding="utf-8"),
            (tmp_path / ".xcode-agent" / "models.toml").read_text(encoding="utf-8"),
        ]
    )
    assert secret not in joined
    assert "OPENAI_API_KEY" in joined
    assert "BRAVE_SEARCH_API_KEY" in joined


def test_init_does_not_overwrite_existing_files_without_force(tmp_path):
    xcode = tmp_path / "XCODE.md"
    xcode.write_text("custom guidance\n", encoding="utf-8")

    result = ProductInitializer(tmp_path).initialize()

    assert xcode.read_text(encoding="utf-8") == "custom guidance\n"
    assert any(
        file_result.path == xcode and file_result.status == "preserved"
        for file_result in result.files
    )


def test_init_force_backs_up_custom_file_before_template_write(tmp_path):
    files = [
        tmp_path / "XCODE.md",
        tmp_path / ".xcode-agent" / "config.toml",
        tmp_path / ".xcode-agent" / "models.toml",
    ]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"custom {path.name}\n", encoding="utf-8")

    result = ProductInitializer(tmp_path).initialize(force=True)

    for path in files:
        backup = path.with_name(f"{path.name}.bak")
        assert backup.read_text(encoding="utf-8") == f"custom {path.name}\n"
        assert "xcode-agent:init-template:v1" in path.read_text(encoding="utf-8")
        assert any(
            file_result.path == path
            and file_result.status == "backed_up_and_overwritten"
            and file_result.backup_path == backup
            for file_result in result.files
        )
