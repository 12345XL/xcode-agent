import json

import pytest

from xcode_agent.platform import PlatformConfig, PlatformError, load_platform_config


def test_default_platform_config_is_local_and_safe():
    config = PlatformConfig.default()

    assert config.api["host"] == "127.0.0.1"
    assert config.api["allow_remote"] is False
    assert config.policy_profile == "default"
    assert config.sandbox_profile == "local_restricted"


def test_json_config_loads_and_cli_overrides_merge(tmp_path):
    path = tmp_path / "platform.json"
    path.write_text(
        json.dumps({"enabled_skills": ["pytest_fix"], "api": {"port": 9000}}),
        encoding="utf-8",
    )

    config = load_platform_config(path, cli_overrides={"api": {"port": 9001}})

    assert config.enabled_skills == ["pytest_fix"]
    assert config.api["host"] == "127.0.0.1"
    assert config.api["port"] == 9001


def test_remote_api_is_rejected():
    with pytest.raises(PlatformError) as exc:
        PlatformConfig.from_mapping({"api": {"host": "0.0.0.0"}})

    assert exc.value.error_code == "platform.remote_api_forbidden"

