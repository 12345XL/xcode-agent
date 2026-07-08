from xcode_agent.agent import AgentTask
from xcode_agent.context.assembler_v2 import ContextRequest
from xcode_agent.context.retriever import ContextRetriever
from xcode_agent.planning import TaskPlan
from xcode_agent.skills import default_skill_registry


def test_context_retriever_collects_rules_docs_plan_skills_and_commands(tmp_path):
    (tmp_path / "XCODE.md").write_text("Use patch flow.", encoding="utf-8")
    (tmp_path / "README.md").write_text("Project readme.", encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text("pytest guide", encoding="utf-8")
    task = AgentTask.create("Fix pytest", workspace=tmp_path)
    plan = TaskPlan.from_parts(
        task_id=task.task_id,
        goal="Fix pytest",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Run pytest",
                "suggested_tools": ["run.pytest"],
                "required_context": ["pytest output"],
            }
        ],
    )
    skill = default_skill_registry().get("pytest_fix")
    assert skill is not None
    request = ContextRequest.create(
        task=task,
        plan=plan,
        selected_skills=[skill],
        available_commands=["run.pytest"],
    )

    items, warnings = ContextRetriever().retrieve(request, root=tmp_path)

    assert warnings == []
    assert {item.source for item in items}.issuperset(
        {"project_rules", "README.md", "docs/guide.md", "plan", "skill", "commands"}
    )
