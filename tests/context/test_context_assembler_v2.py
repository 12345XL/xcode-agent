from xcode_agent.agent import AgentObservation, AgentTask
from xcode_agent.context.assembler_v2 import ContextAssemblerV2
from xcode_agent.context.budget import ContextBudget
from xcode_agent.planning import TaskPlan
from xcode_agent.skills import default_skill_registry


def test_context_assembler_v2_selects_plan_skill_observation_and_budget(tmp_path):
    (tmp_path / "XCODE.md").write_text("Always use patch flow.", encoding="utf-8")
    (tmp_path / "README.md").write_text("pytest project readme", encoding="utf-8")
    task = AgentTask.create("Fix pytest failure", workspace=tmp_path)
    plan = TaskPlan.from_parts(
        task_id=task.task_id,
        goal="Fix pytest",
        step_specs=[
            {
                "kind": "inspect",
                "description": "Inspect pytest output",
                "suggested_tools": ["run.pytest"],
                "required_context": ["pytest output"],
            }
        ],
    )
    skill = default_skill_registry().get("pytest_fix")
    assert skill is not None
    observation = AgentObservation.error(
        "act_1",
        error_code="run.pytest.failed",
        summary="pytest failed with AssertionError in tests/test_app.py",
    )

    bundle = ContextAssemblerV2(budget=ContextBudget(max_chars=3000)).assemble(
        root=tmp_path,
        task=task,
        plan=plan,
        selected_skills=[skill],
        recent_observations=[observation],
        available_commands=["run.pytest", "patch.create"],
    )

    assert bundle.bundle_id.startswith("ctxb_")
    assert "Always use patch flow." in bundle.content
    assert "Runtime Response Policy" in bundle.content
    assert "finish directly without inspecting the workspace" in bundle.content
    assert "Task Plan" in bundle.content
    assert "Skill: pytest_fix" in bundle.content
    assert "AssertionError" in bundle.content
    assert bundle.budget_report.used_chars <= bundle.budget_report.max_chars
    assert bundle.metadata["plan_id"] == plan.plan_id
