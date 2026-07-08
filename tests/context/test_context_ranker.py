from xcode_agent.agent import AgentTask
from xcode_agent.context.assembler_v2 import ContextItem, ContextRequest
from xcode_agent.context.ranker import ContextRanker
from xcode_agent.planning import TaskPlan
from xcode_agent.skills import default_skill_registry


def test_context_ranker_prioritizes_sticky_and_relevant_items(tmp_path):
    task = AgentTask.create("Fix pytest failure", workspace=tmp_path)
    plan = TaskPlan.from_parts(
        task_id=task.task_id,
        goal="Fix pytest",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Inspect failing pytest output",
                "suggested_tools": ["run.pytest"],
                "required_context": ["pytest traceback"],
            }
        ],
    )
    skill = default_skill_registry().get("pytest_fix")
    assert skill is not None
    request = ContextRequest.create(task=task, plan=plan, selected_skills=[skill])
    items = [
        ContextItem.create(
            source="project_rules",
            title="XCODE.md",
            content="Safety",
            metadata={"sticky": True},
        ),
        ContextItem.create(
            source="tests/test_app.py",
            title="Tests",
            content="pytest traceback AssertionError",
        ),
        ContextItem.create(source="other", title="Other", content="unrelated"),
    ]

    ranked = ContextRanker().rank(items, request)

    assert ranked[0].source == "project_rules"
    assert ranked[1].source == "tests/test_app.py"
    assert ranked[1].relevance_score > ranked[2].relevance_score
    assert "matches" in ranked[1].reason
