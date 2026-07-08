import pytest

from xcode_agent.planning import PlanningError, PlanParser


def test_plan_parser_accepts_valid_plan():
    plan = PlanParser(["run.pytest", "patch.create"]).parse(
        """
        {
          "goal": "Fix pytest",
          "steps": [
            {
              "kind": "inspect",
              "description": "Run pytest",
              "suggested_tools": ["run.pytest"],
              "required_context": [],
              "success_criteria": ["failure captured"]
            },
            {
              "kind": "edit",
              "description": "Create patch",
              "suggested_tools": ["patch.create"],
              "required_context": ["failing test"],
              "success_criteria": ["patch created"]
            }
          ]
        }
        """,
        task_id="task_1",
    )

    assert plan.goal == "Fix pytest"
    assert plan.task_id == "task_1"
    assert [step.kind for step in plan.steps] == ["inspect", "edit"]
    assert [step.step_key for step in plan.steps] == ["step_1", "step_2"]
    assert [step.depends_on for step in plan.steps] == [[], []]


def test_plan_parser_accepts_dag_keys_and_dependencies():
    plan = PlanParser(["workspace.info", "run.pytest"]).parse(
        """
        {
          "goal": "Inspect in parallel",
          "steps": [
            {
              "key": "inspect_workspace",
              "kind": "inspect",
              "description": "Inspect workspace",
              "depends_on": [],
              "suggested_tools": ["workspace.info"],
              "required_context": [],
              "success_criteria": []
            },
            {
              "key": "verify",
              "kind": "verify",
              "description": "Run tests",
              "depends_on": ["inspect_workspace"],
              "suggested_tools": ["run.pytest"],
              "required_context": [],
              "success_criteria": []
            }
          ]
        }
        """,
        task_id="task_1",
    )

    assert [step.step_key for step in plan.steps] == ["inspect_workspace", "verify"]
    assert plan.steps[0].metadata["depends_on_declared"] is True
    assert plan.steps[1].depends_on == ["inspect_workspace"]


@pytest.mark.parametrize(
    ("text", "error_code"),
    [
        ("not json", "planning.plan_parse_failed"),
        ('{"goal":"x","steps":[]}', "planning.empty_plan"),
        (
            '{"steps":[{"kind":"inspect","description":"x","suggested_tools":[]}]}',
            "planning.invalid_plan",
        ),
        (
            '{"goal":"x","steps":[{"description":"x","suggested_tools":[]}]}',
            "planning.invalid_step",
        ),
        (
            '{"goal":"x","steps":[{"kind":"inspect","suggested_tools":[]}]}',
            "planning.invalid_step",
        ),
        (
            '{"goal":"x","steps":[{"kind":"inspect","description":"x",'
            '"suggested_tools":{}}]}',
            "planning.invalid_step",
        ),
        (
            '{"goal":"x","steps":[{"kind":"inspect","description":"x",'
            '"suggested_tools":[],"args":[]}]}',
            "planning.invalid_step",
        ),
        (
            '{"goal":"x","steps":[{"kind":"inspect","description":"x",'
            '"suggested_tools":["unknown.tool"]}]}',
            "planning.disallowed_tool",
        ),
        (
            '{"goal":"x","steps":[{"kind":"inspect","description":"x",'
            '"suggested_tools":["bash"]}]}',
            "planning.disallowed_tool",
        ),
        (
            '{"goal":"x","steps":['
            '{"key":"a","kind":"inspect","description":"x","suggested_tools":[]},'
            '{"key":"a","kind":"inspect","description":"x","suggested_tools":[]}]}',
            "planning.dag_duplicate_key",
        ),
        (
            '{"goal":"x","steps":['
            '{"key":"a","kind":"inspect","description":"x","depends_on":["missing"],'
            '"suggested_tools":[]}]}',
            "planning.dag_unknown_dependency",
        ),
        (
            '{"goal":"x","steps":['
            '{"key":"a","kind":"inspect","description":"x","depends_on":["a"],'
            '"suggested_tools":[]}]}',
            "planning.dag_self_dependency",
        ),
        (
            '{"goal":"x","steps":['
            '{"key":"a","kind":"inspect","description":"x","depends_on":["b"],'
            '"suggested_tools":[]},'
            '{"key":"b","kind":"inspect","description":"x","suggested_tools":[]}]}',
            "planning.dag_forward_dependency",
        ),
    ],
)
def test_plan_parser_rejects_invalid_plans(text, error_code):
    with pytest.raises(PlanningError) as exc:
        PlanParser(["run.pytest"]).parse(text, task_id="task_1")

    assert exc.value.error_code == error_code
