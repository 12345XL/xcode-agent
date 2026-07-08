from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from xcode_agent.llm.profiles import ModelProfile, builtin_model_profiles, load_model_profiles
from xcode_agent.platform.config import PlatformConfig
from xcode_agent.platform.errors import PlatformError
from xcode_agent.web.config import WebSearchConfig

CONFIG_DIR_NAME = ".xcode-agent"
CONFIG_HOME_ENV = "XCODE_AGENT_CONFIG_HOME"


class ProductConfigLoader:
    def __init__(
        self,
        root: str | Path = ".",
        *,
        user_config_dir: str | Path | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.user_config_dir = (
            Path(user_config_dir).resolve()
            if user_config_dir is not None
            else default_user_config_dir()
        )

    @property
    def workspace_config_path(self) -> Path:
        return self.root / CONFIG_DIR_NAME / "config.toml"

    @property
    def workspace_models_path(self) -> Path:
        return self.root / CONFIG_DIR_NAME / "models.toml"

    @property
    def user_config_path(self) -> Path:
        return self.user_config_dir / "config.toml"

    @property
    def user_models_path(self) -> Path:
        return self.user_config_dir / "models.toml"

    def load_platform_config(
        self,
        *,
        cli_overrides: dict[str, Any] | None = None,
    ) -> PlatformConfig:
        config = PlatformConfig.default()
        for path in [self.user_config_path, self.workspace_config_path]:
            if path.exists():
                config = config.merge(_load_platform_mapping(path))
        return config.merge(cli_overrides)

    def load_web_search_config(
        self,
        *,
        cli_overrides: dict[str, Any] | None = None,
    ) -> WebSearchConfig:
        config = WebSearchConfig.default()
        for path in [self.user_config_path, self.workspace_config_path]:
            if path.exists():
                config = config.merge(_load_web_search_mapping(path))
        return config.merge(cli_overrides)

    def list_model_profiles(self) -> list[ModelProfile]:
        profiles = {profile.name: profile for profile in builtin_model_profiles()}
        for path in [
            self.user_config_path,
            self.user_models_path,
            self.workspace_config_path,
            self.workspace_models_path,
        ]:
            if path.exists():
                profiles.update(load_model_profiles(path))
        return sorted(profiles.values(), key=lambda profile: profile.name)

    def get_model_profile(
        self,
        name: str,
        *,
        cli_overrides: dict[str, Any] | None = None,
    ) -> ModelProfile | None:
        for profile in self.list_model_profiles():
            if profile.name == name:
                if cli_overrides:
                    return profile.with_overrides(
                        model=cli_overrides.get("model"),
                        base_url=cli_overrides.get("base_url"),
                        temperature=cli_overrides.get("temperature"),
                    )
                return profile
        return None

    def require_model_profile(
        self,
        name: str,
        *,
        cli_overrides: dict[str, Any] | None = None,
    ) -> ModelProfile:
        profile = self.get_model_profile(name, cli_overrides=cli_overrides)
        if profile is None:
            raise PlatformError(
                f"Model profile not found: {name}",
                error_code="llm.provider_not_configured",
            )
        return profile

    def validate(self) -> dict[str, Any]:
        platform_config = self.load_platform_config()
        profiles = self.list_model_profiles()
        if platform_config.model_profile is not None:
            self.require_model_profile(platform_config.model_profile)
        platform = platform_config.to_dict()
        platform["mcp"] = platform_config.mcp.to_dict(redact=True)
        return {
            "platform": platform,
            "web_search": self.load_web_search_config().to_dict(),
            "model_profiles": [profile.to_dict() for profile in profiles],
        }

    def show(self) -> dict[str, Any]:
        return {
            "merge_order": [
                "CLI arguments",
                "workspace .xcode-agent/models.toml",
                "workspace .xcode-agent/config.toml",
                "user models.toml",
                "user config.toml",
                "built-in defaults",
            ],
            "secrets": "resolved dynamically by SecretResolver and excluded from merge",
            "paths": {
                "workspace_config": str(self.workspace_config_path),
                "workspace_models": str(self.workspace_models_path),
                "user_config": str(self.user_config_path),
                "user_models": str(self.user_models_path),
            },
            "platform": self._redacted_platform_config(),
            "web_search": self.load_web_search_config().to_dict(redact=True),
            "model_profiles": [
                profile.to_dict(redact=True) for profile in self.list_model_profiles()
            ],
        }

    def _redacted_platform_config(self) -> dict[str, Any]:
        config = self.load_platform_config()
        data = config.to_dict()
        data["mcp"] = config.mcp.to_dict(redact=True)
        return data


def default_user_config_dir() -> Path:
    override = os.environ.get(CONFIG_HOME_ENV)
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".config" / "xcode-agent").resolve()


def _load_platform_mapping(path: Path) -> dict[str, Any]:
    from xcode_agent.platform.config import _load_config_mapping

    data = dict(_load_config_mapping(path))
    data.pop("models", None)
    return data


def _load_web_search_mapping(path: Path) -> dict[str, Any]:
    from xcode_agent.platform.config import _load_config_mapping

    data = dict(_load_config_mapping(path))
    web = data.get("web", {})
    if not isinstance(web, dict):
        raise PlatformError("[web] must be a table.", error_code="platform.config_invalid")
    search = web.get("search", {})
    if not isinstance(search, dict):
        raise PlatformError("[web.search] must be a table.", error_code="platform.config_invalid")
    return dict(search)
