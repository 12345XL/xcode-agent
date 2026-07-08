from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from xcode_agent.llm.client import LLMClient
from xcode_agent.llm.fake import FakeLLMClient
from xcode_agent.llm.openai_compatible import OpenAICompatibleLLMClient
from xcode_agent.llm.profiles import ModelProfile


@dataclass(frozen=True)
class ResolvedLLM:
    client: LLMClient
    profile: ModelProfile


def resolve_llm(
    root: str | Path = ".",
    *,
    profile_name: str | None = None,
    legacy_backend: str | None = None,
    fake_responses: list[str] | None = None,
) -> ResolvedLLM:
    """Resolve the configured model without silently falling back to fake.

    ``fake`` remains available when a caller explicitly selects it, or when a
    caller supplies scripted fake responses for a deterministic test. Normal
    production resolution uses the workspace profile and then the real
    built-in ``default`` profile.
    """

    from xcode_agent.config.product import ProductConfigLoader

    loader = ProductConfigLoader(root)
    selected = profile_name
    if selected is None and legacy_backend is not None:
        selected = "fake" if legacy_backend == "fake" else "default"
    if selected is None and fake_responses:
        selected = "fake"
    if selected is None:
        selected = loader.load_platform_config().model_profile or "default"

    profile = loader.require_model_profile(selected)
    if profile.provider == "fake":
        return ResolvedLLM(FakeLLMClient(fake_responses), profile)
    return ResolvedLLM(OpenAICompatibleLLMClient(profile=profile), profile)
