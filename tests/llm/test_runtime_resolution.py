from xcode_agent.config import ProductInitializer
from xcode_agent.llm import OpenAICompatibleLLMClient
from xcode_agent.llm.runtime import resolve_llm


def test_runtime_resolution_uses_configured_real_profile_by_default(tmp_path):
    ProductInitializer(tmp_path).initialize()

    resolved = resolve_llm(tmp_path)

    assert resolved.profile.name == "default"
    assert isinstance(resolved.client, OpenAICompatibleLLMClient)
