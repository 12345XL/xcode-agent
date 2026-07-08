import json

from xcode_agent.agent import AgentTask
from xcode_agent.llm import FakeLLMClient
from xcode_agent.planning import LLMPlanner, PlanRequest


def test_llm_planner_uses_model_response_and_plan_parser(tmp_path):
    client = FakeLLMClient(
        [
            json.dumps(
                {
                    "goal": "Inspect safely",
                    "steps": [
                        {
                            "kind": "inspect",
                            "description": "Inspect the workspace",
                            "suggested_tools": ["workspace.info"],
                            "required_context": ["workspace rules"],
                            "success_criteria": ["workspace inspected"],
                        }
                    ],
                }
            )
        ]
    )
    planner = LLMPlanner(client, model="test-model")
    request = PlanRequest.create(
        task=AgentTask.create("Inspect", workspace=tmp_path),
        available_commands=["workspace.info"],
    )

    response = planner.create_plan(request)

    assert response.status == "ok"
    assert response.plan is not None
    assert response.plan.steps[0].suggested_tools == ["workspace.info"]
    assert response.metadata["planner"] == "llm"
    assert client.requests[0].model == "test-model"
