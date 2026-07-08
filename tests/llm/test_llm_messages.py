from xcode_agent.llm import LLMMessage, LLMRequest, LLMResponse, LLMToolCall


def test_llm_messages_requests_and_responses_are_structured():
    message = LLMMessage(role="user", content="Hello")
    request = LLMRequest.create([message], model="test-model")
    response = LLMResponse.from_text("{}", model="test-model")

    assert message.to_dict() == {"role": "user", "content": "Hello"}
    assert request.request_id.startswith("llmreq_")
    assert response.response_id.startswith("llmres_")


def test_llm_messages_support_openai_compatible_tool_calls():
    tool_call = LLMToolCall(
        tool_call_id="call_1",
        name="workspace__info",
        arguments={},
        raw_arguments="{}",
    )
    assistant = LLMMessage(
        role="assistant",
        content="",
        metadata={"tool_calls": [tool_call.to_assistant_tool_call()]},
    )
    tool = LLMMessage(
        role="tool",
        content="workspace ok",
        metadata={"tool_call_id": "call_1"},
    )

    assert assistant.to_dict() == {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "workspace__info", "arguments": "{}"},
            }
        ],
    }
    assert tool.to_dict() == {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": "workspace ok",
    }


def test_llm_messages_preserve_assistant_reasoning_content():
    assistant = LLMMessage(
        role="assistant",
        content="",
        metadata={"reasoning_content": "thinking trace"},
    )

    assert assistant.to_dict() == {
        "role": "assistant",
        "content": "",
        "reasoning_content": "thinking trace",
    }
