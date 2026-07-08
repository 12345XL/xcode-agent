from xcode_agent.agent import AgentRuntime
from xcode_agent.llm import ModelProfile, OpenAICompatibleLLMClient, SecretResolver


class StubTransport:
    def __init__(self):
        self.requests = []

    def post_chat_completion(self, request, *, timeout_seconds):
        self.requests.append(request)
        return {
            "model": "stub-model",
            "choices": [
                {"message": {"content": '{"type":"finish","final_message":"Done."}'}}
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }


def test_agent_runtime_accepts_openai_compatible_client_stub(tmp_path):
    transport = StubTransport()
    profile = ModelProfile.from_mapping(
        "stub",
        {"model": "stub-model", "api_key_env": "STUB_API_KEY"},
    )
    client = OpenAICompatibleLLMClient(
        profile=profile,
        secret_resolver=SecretResolver({"STUB_API_KEY": "sk-test-secret"}),
        transport=transport,
    )
    runtime = AgentRuntime(llm_client=client, model=profile.model)

    result = runtime.run("Inspect", workspace=tmp_path)

    assert result.status == "ok"
    assert result.final_message == "Done."
    assert transport.requests[0]["model"] == "stub-model"
