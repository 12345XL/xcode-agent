from xcode_agent.platform_api.schemas import APIResponse, RunCreateRequest


def test_api_response_serializes():
    response = APIResponse(ok=True, content={"x": 1})

    assert response.to_dict()["ok"] is True
    assert response.to_dict()["content"]["x"] == 1


def test_run_create_request_from_mapping():
    request = RunCreateRequest.from_mapping({"task": "Inspect", "workspace": ".", "plan": False})

    assert request.task == "Inspect"
    assert request.plan is False

