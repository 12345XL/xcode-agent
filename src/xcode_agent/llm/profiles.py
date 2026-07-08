from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from xcode_agent.llm.errors import LLMConfigurationError


@dataclass(frozen=True)
class ModelProfile:
    name: str
    provider: str = "openai-compatible"
    model: str = "gpt-4.1-mini"
    base_url: str | None = "https://api.openai.com/v1"
    api_key_env: str | None = "OPENAI_API_KEY"
    timeout_seconds: int = 60
    max_retries: int = 2
    temperature: float = 0.2
    context_window_tokens: int = 128_000
    max_output_tokens: int | None = None
    reasoning_reserve_tokens: int = 0
    summary_reserve_tokens: int = 20_000
    compact_buffer_tokens: int = 13_000
    provider_error_margin_tokens: int = 10_000
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def default(cls) -> ModelProfile:
        return cls(
            name="default",
            context_window_tokens=1_047_576,
            max_output_tokens=32_768,
        )

    @classmethod
    def fake(cls) -> ModelProfile:
        return cls(
            name="fake",
            provider="fake",
            model="fake",
            base_url=None,
            api_key_env=None,
            timeout_seconds=1,
            max_retries=0,
            temperature=0.0,
            context_window_tokens=16_000,
            max_output_tokens=None,
            reasoning_reserve_tokens=0,
            summary_reserve_tokens=0,
            compact_buffer_tokens=0,
            provider_error_margin_tokens=0,
        )

    @classmethod
    def from_mapping(cls, name: str, data: dict[str, Any]) -> ModelProfile:
        provider = str(data.get("provider", cls.default().provider))
        defaults = cls.fake() if provider == "fake" else cls.default()
        model = str(data.get("model", defaults.model))
        context_window_tokens = (
            int(data["context_window_tokens"])
            if data.get("context_window_tokens") is not None
            else (
                defaults.context_window_tokens
                if provider == "fake"
                else infer_context_window_tokens(model)
            )
        )
        return cls(
            name=name,
            provider=provider,
            model=model,
            base_url=(
                str(data["base_url"]).rstrip("/")
                if data.get("base_url") is not None
                else defaults.base_url
            ),
            api_key_env=(
                str(data["api_key_env"])
                if "api_key_env" in data and data.get("api_key_env") is not None
                else defaults.api_key_env
            ),
            timeout_seconds=int(data.get("timeout_seconds", defaults.timeout_seconds)),
            max_retries=int(data.get("max_retries", defaults.max_retries)),
            temperature=float(data.get("temperature", defaults.temperature)),
            context_window_tokens=context_window_tokens,
            max_output_tokens=(
                int(data["max_output_tokens"])
                if data.get("max_output_tokens") is not None
                else defaults.max_output_tokens
            ),
            reasoning_reserve_tokens=int(
                data.get("reasoning_reserve_tokens", defaults.reasoning_reserve_tokens)
            ),
            summary_reserve_tokens=int(
                data.get("summary_reserve_tokens", defaults.summary_reserve_tokens)
            ),
            compact_buffer_tokens=int(
                data.get("compact_buffer_tokens", defaults.compact_buffer_tokens)
            ),
            provider_error_margin_tokens=int(
                data.get(
                    "provider_error_margin_tokens",
                    defaults.provider_error_margin_tokens,
                )
            ),
            metadata=dict(data.get("metadata", {})),
        ).validate()

    def with_overrides(
        self,
        *,
        model: str | None = None,
        base_url: str | None = None,
        temperature: float | None = None,
    ) -> ModelProfile:
        return replace(
            self,
            model=model or self.model,
            base_url=base_url.rstrip("/") if base_url else self.base_url,
            temperature=temperature if temperature is not None else self.temperature,
        ).validate()

    def validate(self) -> ModelProfile:
        if self.provider not in {"openai-compatible", "fake"}:
            raise LLMConfigurationError(
                f"Unsupported model provider: {self.provider}",
                error_code="llm.provider_not_configured",
            )
        if not self.model:
            raise LLMConfigurationError("Model name is required.", error_code="llm.config_invalid")
        if self.provider == "openai-compatible" and not self.base_url:
            raise LLMConfigurationError("base_url is required.", error_code="llm.config_invalid")
        if self.timeout_seconds <= 0:
            raise LLMConfigurationError(
                "timeout_seconds must be positive.",
                error_code="llm.config_invalid",
            )
        if self.max_retries < 0:
            raise LLMConfigurationError(
                "max_retries must be non-negative.",
                error_code="llm.config_invalid",
            )
        if self.context_window_tokens < 16_000:
            raise LLMConfigurationError(
                "context_window_tokens must be at least 16000.",
                error_code="llm.config_invalid",
            )
        if self.max_output_tokens is not None and self.max_output_tokens <= 0:
            raise LLMConfigurationError(
                "max_output_tokens must be positive.",
                error_code="llm.config_invalid",
            )
        if (
            self.reasoning_reserve_tokens < 0
            or self.summary_reserve_tokens < 0
            or self.compact_buffer_tokens < 0
            or self.provider_error_margin_tokens < 0
        ):
            raise LLMConfigurationError(
                "context reserve values must be non-negative.",
                error_code="llm.config_invalid",
            )
        total_reserved = (
            (self.max_output_tokens or 0)
            + self.reasoning_reserve_tokens
            + self.summary_reserve_tokens
            + self.compact_buffer_tokens
            + self.provider_error_margin_tokens
        )
        if total_reserved >= self.context_window_tokens:
            raise LLMConfigurationError(
                "context reserves must be smaller than the context window.",
                error_code="llm.config_invalid",
            )
        return self

    @property
    def usable_input_tokens(self) -> int:
        return (
            self.context_window_tokens
            - (self.max_output_tokens or 0)
            - self.reasoning_reserve_tokens
            - self.summary_reserve_tokens
            - self.compact_buffer_tokens
            - self.provider_error_margin_tokens
        )

    def to_dict(self, *, redact: bool = True) -> dict[str, Any]:
        return {
            "name": self.name,
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "api_key_env": self.api_key_env,
            "api_key": "<redacted>" if redact and self.api_key_env else None,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
            "temperature": self.temperature,
            "context_window_tokens": self.context_window_tokens,
            "max_output_tokens": self.max_output_tokens,
            "reasoning_reserve_tokens": self.reasoning_reserve_tokens,
            "summary_reserve_tokens": self.summary_reserve_tokens,
            "compact_buffer_tokens": self.compact_buffer_tokens,
            "provider_error_margin_tokens": self.provider_error_margin_tokens,
            "metadata": self.metadata,
        }


class ModelProfileStore:
    def __init__(self, root: str | Path = ".") -> None:
        self.root = Path(root)

    def list_profiles(self) -> list[ModelProfile]:
        profiles = {profile.name: profile for profile in builtin_model_profiles()}
        for path in self._candidate_paths():
            if path.exists():
                profiles.update(load_model_profiles(path))
        return sorted(profiles.values(), key=lambda profile: profile.name)

    def get(self, name: str) -> ModelProfile | None:
        for profile in self.list_profiles():
            if profile.name == name:
                return profile
        return None

    def require(self, name: str) -> ModelProfile:
        profile = self.get(name)
        if profile is None:
            raise LLMConfigurationError(
                f"Model profile not found: {name}",
                error_code="llm.provider_not_configured",
            )
        return profile

    def _candidate_paths(self) -> list[Path]:
        return [self.root / ".xcode-agent" / "models.toml"]


def builtin_model_profiles() -> list[ModelProfile]:
    return [ModelProfile.default(), ModelProfile.fake()]


def infer_context_window_tokens(model: str) -> int:
    normalized = model.strip().lower()
    if normalized in {
        "deepseek-v4-pro",
        "deepseek-v4-flash",
        "deepseek-chat",
        "deepseek-reasoner",
    }:
        return 1_000_000
    if normalized.startswith("gpt-4.1"):
        return 1_047_576
    if normalized.startswith("gpt-5"):
        return 400_000
    if normalized.startswith("gemini-2") or normalized.startswith("gemini-3"):
        return 1_048_576
    return 128_000


def load_model_profiles(path: str | Path) -> dict[str, ModelProfile]:
    source = Path(path)
    data = tomllib.loads(source.read_text(encoding="utf-8"))
    models = data.get("models", {})
    if not isinstance(models, dict):
        raise LLMConfigurationError(
            "models.toml must contain a [models] table.",
            error_code="llm.config_invalid",
        )
    profiles: dict[str, ModelProfile] = {}
    for name, value in models.items():
        if not isinstance(value, dict):
            raise LLMConfigurationError(
                f"Model profile must be a table: {name}",
                error_code="llm.config_invalid",
            )
        profiles[str(name)] = ModelProfile.from_mapping(str(name), value)
    return profiles
