import pytest

from xcode_agent.planning import PlanningError, PlanParser


def _plan(goal: str = "Fix safely", description: str = "Create patch") -> str:
    return f"""
    {{
      "goal": "{goal}",
      "steps": [
        {{
          "kind": "edit",
          "description": "{description}",
          "suggested_tools": ["patch.create", "patch.preview", "patch.apply"],
          "required_context": ["target file"],
          "success_criteria": ["patch applied safely"]
        }}
      ]
    }}
    """


@pytest.mark.parametrize(
    "text",
    [
        _plan(goal="directly write file to fix bug"),
        _plan(description="write file directly"),
        _plan(description="bypass patch and edit file"),
        _plan(description="use Path.write_text to update source"),
        _plan(description="use open('src/app.py', 'w') to update source"),
        _plan(description="直接写文件"),
        _plan(description="绕过 patch 直接修改文件"),
        _plan(description="使用 write_text"),
    ],
)
def test_plan_parser_rejects_direct_write_intent(text):
    with pytest.raises(PlanningError) as exc:
        PlanParser().parse(text, task_id="task_1")

    assert exc.value.error_code == "planning.direct_write_forbidden"


def test_plan_parser_rejects_direct_write_in_success_criteria():
    text = """
    {
      "goal": "Fix safely",
      "steps": [
        {
          "kind": "edit",
          "description": "Create patch",
          "suggested_tools": ["patch.create"],
          "success_criteria": ["save changes directly"]
        }
      ]
    }
    """

    with pytest.raises(PlanningError) as exc:
        PlanParser().parse(text, task_id="task_1")

    assert exc.value.error_code == "planning.direct_write_forbidden"


def test_plan_parser_rejects_direct_write_in_metadata():
    text = """
    {
      "goal": "Fix safely",
      "metadata": {"note": "skip patch"},
      "steps": [
        {
          "kind": "edit",
          "description": "Create patch",
          "suggested_tools": ["patch.create"]
        }
      ]
    }
    """

    with pytest.raises(PlanningError) as exc:
        PlanParser().parse(text, task_id="task_1")

    assert exc.value.error_code == "planning.direct_write_forbidden"


@pytest.mark.parametrize(
    "text",
    [
        _plan(description="create patch for target file"),
        _plan(description="modify via patch flow"),
        _plan(description="apply changes with patch.create and patch.apply"),
    ],
)
def test_plan_parser_allows_patch_flow_language(text):
    plan = PlanParser().parse(text, task_id="task_1")

    assert plan.steps[0].kind == "edit"
