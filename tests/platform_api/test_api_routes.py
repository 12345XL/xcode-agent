from xcode_agent.commands import default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.llm import FakeLLMClient
from xcode_agent.planning import FakePlanner
from xcode_agent.platform_api import LocalPlatformAPI
from xcode_agent.workspace.workspace import Workspace


def _test_api(root) -> LocalPlatformAPI:
    return LocalPlatformAPI(
        root=root,
        llm_client=FakeLLMClient(['{"type":"finish","final_message":"Done."}']),
        planner=FakePlanner(),
    )


def test_platform_api_lists_skills_and_creates_plan(tmp_path):
    api = _test_api(tmp_path)

    skills = api.handle("GET", "/skills")
    plan = api.handle("POST", "/plans", {"task": "Inspect", "workspace": str(tmp_path)})

    assert skills.ok is True
    assert "pytest_fix" in {skill["name"] for skill in skills.content}
    assert plan.ok is True
    assert plan.content["plan_id"].startswith("plan_")


def test_platform_api_registers_workspaces(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    api = _test_api(tmp_path)

    response = api.handle("POST", "/workspaces", {"root": str(project)})

    assert response.ok is True
    assert response.content["root"] == str(project.resolve())


def test_platform_api_run_routes_include_events_and_checkpoints(tmp_path):
    Workspace.init(tmp_path)
    api = _test_api(tmp_path)

    created = api.handle(
        "POST",
        "/runs",
        {"task": "Inspect", "workspace": str(tmp_path), "plan": False},
    )
    run_id = created.content["run_id"]
    fetched = api.handle("GET", f"/runs/{run_id}")
    events = api.handle("GET", f"/runs/{run_id}/events")
    checkpoints = api.handle("GET", f"/runs/{run_id}/checkpoints")

    assert fetched.ok is True
    assert events.ok is True
    assert events.content["run_id"] == run_id
    assert "agent.run.started" in {event["event_type"] for event in events.content["events"]}
    assert checkpoints.ok is True
    assert checkpoints.content["run_id"] == run_id


def test_platform_api_unknown_run_events_returns_clear_error(tmp_path):
    api = _test_api(tmp_path)

    response = api.handle("GET", "/runs/run_missing/events")

    assert response.ok is False
    assert response.metadata["error_code"] == "platform_api.run_not_found"


def test_platform_api_skill_and_patch_routes_are_covered(tmp_path):
    Workspace.init(tmp_path)
    target = tmp_path / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    runtime = SessionRuntime(default_command_registry())
    patch = runtime.run(
        "patch.create",
        {"path": "example.py", "content": "value = 2\n"},
        workspace=tmp_path,
        cwd=tmp_path,
    )
    api = _test_api(tmp_path)

    skills = api.handle("GET", "/skills")
    skill = api.handle("GET", f"/skills/{skills.content[0]['name']}")
    approved = api.handle(
        "POST",
        f"/patches/{patch.content['patch_id']}/approve",
        {"workspace": str(tmp_path), "apply": False, "reason": "route coverage"},
    )
    rollback = api.handle("POST", f"/patches/{patch.content['patch_id']}/rollback")

    assert skill.ok is True
    assert approved.ok is True
    assert approved.content["decision"] == "approved"
    assert approved.content["applied"] is False
    assert rollback.ok is False
    assert rollback.metadata["error_code"] in {"patch.conflict", "patch.not_found"}
