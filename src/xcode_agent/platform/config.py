from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from xcode_agent.external_tools.mcp_config import MCPConfig
from xcode_agent.platform.errors import PlatformError
from xcode_agent.platform.profiles import (
    PolicyProfile,
    SandboxProfile,
    default_policy_profiles,
    default_sandbox_profiles,
)


@dataclass(frozen=True)
class PlatformConfig:
    mode: str = "local"
    policy_profile: str = "default"
    sandbox_profile: str = "local_restricted"
    model_profile: str | None = None
    enabled_skills: list[str] = field(default_factory=list)
    api: dict[str, Any] = field(
        default_factory=lambda: {"host": "127.0.0.1", "port": 8765, "allow_remote": False}
    )
    eval: dict[str, Any] = field(default_factory=dict)
    mcp: MCPConfig = field(default_factory=MCPConfig.default)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def default(cls) -> PlatformConfig:
        return cls()

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> PlatformConfig:
        try:
            config = cls(
                mode=str(data.get("mode", "local")),
                policy_profile=str(data.get("policy_profile", "default")),
                sandbox_profile=str(data.get("sandbox_profile", "local_restricted")),
                model_profile=(
                    str(data["model_profile"]) if data.get("model_profile") is not None else None
                ),
                enabled_skills=list(data.get("enabled_skills", [])),
                api={**cls.default().api, **dict(data.get("api", {}))},
                eval=dict(data.get("eval", {})),
                mcp=MCPConfig.from_mapping(dict(data.get("mcp", {}))),
                metadata=dict(data.get("metadata", {})),
            )
        except Exception as exc:
            raise PlatformError(str(exc), error_code="platform.config_invalid") from exc
        validate_platform_config(config)
        return config

    def merge(self, override: dict[str, Any] | None = None) -> PlatformConfig:
        if not override:
            return self
        merged = self.to_dict()
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
        return PlatformConfig.from_mapping(merged)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "policy_profile": self.policy_profile,
            "sandbox_profile": self.sandbox_profile,
            "model_profile": self.model_profile,
            "enabled_skills": self.enabled_skills,
            "api": self.api,
            "eval": self.eval,
            "mcp": self.mcp.to_dict(),
            "metadata": self.metadata,
        }

    def with_overrides(self, **kwargs: Any) -> PlatformConfig:
        return PlatformConfig.from_mapping(replace(self, **kwargs).to_dict())


def load_platform_config(
    path: str | Path | None = None,
    *,
    cli_overrides: dict[str, Any] | None = None,
) -> PlatformConfig:
    config = PlatformConfig.default()
    if path is not None:
        config = config.merge(_load_config_mapping(Path(path)))
    return config.merge(cli_overrides)


def resolve_policy_profile(config: PlatformConfig) -> PolicyProfile:
    profiles = default_policy_profiles()
    try:
        return profiles[config.policy_profile]
    except KeyError as exc:
        raise PlatformError(
            f"Unknown policy profile: {config.policy_profile}",
            error_code="platform.profile_not_found",
        ) from exc


def resolve_sandbox_profile(config: PlatformConfig) -> SandboxProfile:
    profiles = default_sandbox_profiles()
    try:
        return profiles[config.sandbox_profile]
    except KeyError as exc:
        raise PlatformError(
            f"Unknown sandbox profile: {config.sandbox_profile}",
            error_code="platform.profile_not_found",
        ) from exc


def validate_platform_config(config: PlatformConfig) -> None:
    if config.mode not in {"local", "test"}:
        raise PlatformError("Unsupported platform mode.", error_code="platform.config_invalid")
    if config.api.get("host") != "127.0.0.1" and not config.api.get("allow_remote", False):
        raise PlatformError(
            "Remote API host requires allow_remote=true.",
            error_code="platform.remote_api_forbidden",
        )
    if config.api.get("allow_remote", False):
        raise PlatformError(
            "Remote API access is disabled in Phase E v1.",
            error_code="platform.remote_api_forbidden",
        )
    resolve_policy_profile(config)
    resolve_sandbox_profile(config)


def _load_config_mapping(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise PlatformError(f"Config not found: {path}", error_code="platform.config_not_found")
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise PlatformError(
                "JSON config must be an object.",
                error_code="platform.config_invalid",
            )
        return data
    if path.suffix.lower() == ".toml":
        import tomllib

        with path.open("rb") as f:
            return dict(tomllib.load(f))
    raise PlatformError("Unsupported config format.", error_code="platform.config_invalid")
