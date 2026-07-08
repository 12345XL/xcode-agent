import pytest

from xcode_agent.llm import (
    LLMMessage,
    LLMRequest,
    ModelProfile,
    OpenAICompatibleLLMClient,
    SecretResolver,
)
from xcode_agent.llm.errors import LLMRequestError, LLMResponseError


class FakeTransport:
    def __init__(self, responses=None, failures=None):
        self.responses = list(responses or [])
        self.failures = list(failures or [])
        self.requests = []

    def post_chat_completion(self, request, *, timeout_seconds):
        self.requests.append((request, timeout_seconds))
        if self.failures:
            raise self.failures.pop(0)
        return self.responses.pop(0)


def _request():
    return LLMRequest.create([LLMMessage(role="user", content="Hello")])


def _response(content='{"type":"finish","final_message":"Done."}'):
    return {
        "model": "test-model",
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8},
    }


def test_openai_compatible_client_builds_chat_completion_request():
    profile = ModelProfile.from_mapping(
        "test",
        {
            "model": "test-model",
            "base_url": "https://example.test/v1",
            "api_key_env": "TEST_API_KEY",
            "timeout_seconds": 9,
            "temperature": 0.3,
        },
    )
    transport = FakeTransport(responses=[_response()])
    client = OpenAICompatibleLLMClient(
        profile=profile,
        secret_resolver=SecretResolver({"TEST_API_KEY": "sk-test-secret"}),
        transport=transport,
    )

    response = client.complete(_request())

    payload, timeout = transport.requests[0]
    assert payload["model"] == "test-model"
    assert payload["messages"] == [{"role": "user", "content": "Hello"}]
    assert payload["temperature"] == 0.3
    assert "Authorization" not in payload
    assert timeout == 9
    assert response.usage["total_tokens"] == 8
    assert response.metadata["provider"] == "openai-compatible"


def test_openai_compatible_client_uses_system_credential_fallback(monkeypatch):
    class StoredKey:
        def get_api_key(self, key_name):
            return "stored-test-secret" if key_name == "TEST_API_KEY" else None

        def set_api_key(self, key_name, value):
            raise AssertionError("not used")

        def delete_api_key(self, key_name):
            raise AssertionError("not used")

    monkeypatch.setenv("TEST_API_KEY", "")
    monkeypatch.setattr(
        "xcode_agent.llm.secrets.SystemCredentialStore",
        lambda: StoredKey(),
    )
    profile = ModelProfile.from_mapping(
        "stored",
        {
            "model": "test-model",
            "base_url": "https://example.test/v1",
            "api_key_env": "TEST_API_KEY",
        },
    )
    transport = FakeTransport(responses=[_response()])
    client = OpenAICompatibleLLMClient(profile=profile, transport=transport)

    response = client.complete(_request())

    assert response.model == "test-model"
    assert len(transport.requests) == 1


def test_openai_compatible_client_sends_tools_and_parses_tool_calls():
    profile = ModelProfile.from_mapping(
        "tools",
        {
            "model": "test-model",
            "base_url": "https://example.test/v1",
            "api_key_env": "TEST_API_KEY",
        },
    )
    transport = FakeTransport(
        responses=[
            {
                "model": "test-model",
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "reasoning_content": "thinking before tool call",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "workspace__info",
                                        "arguments": "{}",
                                    },
                                }
                            ],
                        }
                    }
                ],
                "usage": {"total_tokens": 4},
            }
        ]
    )
    client = OpenAICompatibleLLMClient(
        profile=profile,
        secret_resolver=SecretResolver({"TEST_API_KEY": "sk-test-secret"}),
        transport=transport,
    )
    tools = [
        {
            "type": "function",
            "function": {
                "name": "workspace__info",
                "description": "Show workspace information.",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]

    response = client.complete(
        LLMRequest.create([LLMMessage(role="user", content="Inspect")], tools=tools)
    )

    payload, _timeout = transport.requests[0]
    assert payload["tools"] == tools
    assert response.content == ""
    assert response.tool_calls[0].tool_call_id == "call_1"
    assert response.tool_calls[0].name == "workspace__info"
    assert response.tool_calls[0].arguments == {}
    assert response.metadata["reasoning_content"] == "thinking before tool call"
    assert response.metadata["assistant_tool_calls"][0]["function"]["arguments"] == "{}"


def test_openai_compatible_client_normalizes_object_tool_arguments():
    profile = ModelProfile.from_mapping(
        "object-args",
        {"model": "test-model", "api_key_env": "TEST_API_KEY"},
    )
    transport = FakeTransport(
        responses=[{
            "model": "test-model",
            "id": "resp_object_args",
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_object_args",
                                "type": "function",
                                "function": {
                                    "name": "workspace__info",
                                    "arguments": {"root": "."},
                                },
                            }
                        ],
                    }
                }
            ],
        }]
    )
    client = OpenAICompatibleLLMClient(
        profile=profile,
        secret_resolver=SecretResolver({"TEST_API_KEY": "sk-test-secret"}),
        transport=transport,
    )

    response = client.complete(_request())

    assert response.tool_calls[0].arguments == {"root": "."}
    assert response.tool_calls[0].raw_arguments == '{"root": "."}'
    assert response.tool_calls[0].metadata["arguments_normalized"] is True


def test_openai_compatible_client_retries_request_errors():
    profile = ModelProfile.from_mapping(
        "retry",
        {"model": "test-model", "api_key_env": "TEST_API_KEY", "max_retries": 1},
    )
    transport = FakeTransport(
        responses=[_response()],
        failures=[LLMRequestError("temporary", error_code="llm.request_failed")],
    )
    client = OpenAICompatibleLLMClient(
        profile=profile,
        secret_resolver=SecretResolver({"TEST_API_KEY": "sk-test-secret"}),
        transport=transport,
    )

    response = client.complete(_request())

    assert response.content.startswith('{"type":"finish"')
    assert len(transport.requests) == 2


def test_openai_compatible_client_redacts_provider_error_secret():
    secret = "sk-test-phase-f-secret-should-not-leak"
    profile = ModelProfile.from_mapping(
        "redact",
        {"model": "test-model", "api_key_env": "TEST_API_KEY", "max_retries": 0},
    )
    transport = FakeTransport(
        failures=[LLMRequestError(f"bad key {secret}", error_code="llm.request_failed")]
    )
    client = OpenAICompatibleLLMClient(
        profile=profile,
        secret_resolver=SecretResolver({"TEST_API_KEY": secret}),
        transport=transport,
    )

    with pytest.raises(LLMRequestError) as exc:
        client.complete(_request())

    assert secret not in str(exc.value)
    assert "<redacted>" in str(exc.value)
    assert exc.value.error_code == "llm.request_failed"


def test_openai_compatible_client_rejects_invalid_response():
    profile = ModelProfile.from_mapping(
        "invalid",
        {"model": "test-model", "api_key_env": "TEST_API_KEY"},
    )
    transport = FakeTransport(responses=[{"choices": []}])
    client = OpenAICompatibleLLMClient(
        profile=profile,
        secret_resolver=SecretResolver({"TEST_API_KEY": "sk-test-secret"}),
        transport=transport,
    )

    with pytest.raises(LLMResponseError) as exc:
        client.complete(_request())

    assert exc.value.error_code == "llm.invalid_response"
