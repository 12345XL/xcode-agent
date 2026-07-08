from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from xcode_agent.platform.errors import PlatformError

SUPPORTED_WEB_SEARCH_PROVIDERS = {"brave", "tavily", "mcp", "fake"}


@dataclass(frozen=True)
class WebSearchConfig:
    provider: str = "brave"
    api_key_env: str | None = "BRAVE_SEARCH_API_KEY"

    @classmethod
    def default(cls) -> WebSearchConfig:
        return cls()

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None = None) -> WebSearchConfig:
        source = data or {}
        provider = str(source.get("provider", "brave")).lower()
        if provider not in SUPPORTED_WEB_SEARCH_PROVIDERS:
            raise PlatformError(
                f"Unsupported web search provider: {provider}",
                error_code="web.search.provider_unconfigured",
            )
        if "api_key_env" in source:
            raw_api_key_env = source.get("api_key_env")
            api_key_env = str(raw_api_key_env) if raw_api_key_env else None
        else:
            api_key_env = default_api_key_env(provider)
        return cls(provider=provider, api_key_env=api_key_env)

    def merge(self, override: dict[str, Any] | None = None) -> WebSearchConfig:
        if not override:
            return self
        provider = str(override.get("provider", self.provider)).lower()
        if "api_key_env" in override:
            api_key_env = override.get("api_key_env")
        elif provider != self.provider:
            api_key_env = default_api_key_env(provider)
        else:
            api_key_env = self.api_key_env
        return WebSearchConfig.from_mapping(
            {
                "provider": provider,
                "api_key_env": api_key_env,
            }
        )

    def to_dict(self, *, redact: bool = True) -> dict[str, str | None]:
        return {
            "provider": self.provider,
            "api_key_env": self.api_key_env,
            "api_key": "<redacted>" if redact and self.api_key_env else None,
        }


def default_api_key_env(provider: str) -> str | None:
    normalized = provider.lower()
    if normalized == "brave":
        return "BRAVE_SEARCH_API_KEY"
    if normalized == "tavily":
        return "TAVILY_API_KEY"
    return None
