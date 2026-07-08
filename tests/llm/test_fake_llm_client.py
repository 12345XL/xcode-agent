from xcode_agent.llm import FakeLLMClient, LLMMessage, LLMRequest


def test_fake_llm_client_pops_responses_and_records_requests():
    client = FakeLLMClient(['{"type":"finish","final_message":"Done."}'])
    request = LLMRequest.create([LLMMessage(role="user", content="Task")])

    response = client.complete(request)
    fallback = client.complete(request)

    assert response.content == '{"type":"finish","final_message":"Done."}'
    assert "No more fake responses" in fallback.content
    assert client.requests == [request, request]
