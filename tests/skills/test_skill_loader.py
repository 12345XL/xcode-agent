import json

import pytest

from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.skills import SkillError, SkillLoader


def _skill_mapping(name: str = "custom_skill") -> dict:
    return {
        "skill_id": f"skl_{name}",
        "name": name,
        "description": "A custom skill.",
        "triggers": ["custom"],
        "recommended_tools": ["workspace.info"],
        "context_rules": [
            {
                "name": "custom_context",
                "include_patterns": ["README.md"],
                "exclude_patterns": [],
                "max_chars": 1000,
            }
        ],
        "validation_rules": [
            {
                "command_name": "tool.list",
                "args": {},
                "required": False,
            }
        ],
        "safety_rules": ["Do not execute tools from the loader."],
    }


def test_skill_loader_load_builtins_emits_loaded_event():
    sink = TestEventSink()
    loader = SkillLoader(event_bus=EventBus([sink]), turn_id="test")

    skills = loader.load_builtins()

    assert {skill.name for skill in skills}.issuperset(
        {
            "pytest_fix",
            "ruff_fix",
            "compile_validation",
            "patch_edit",
            "docs_update",
            "workspace_security",
        }
    )
    assert "skill.loaded" in sink.event_types()


def test_skill_loader_load_from_mapping_creates_valid_skill():
    skill = SkillLoader().load_from_mapping(_skill_mapping())

    assert skill.name == "custom_skill"
    assert skill.skill_id == "skl_custom_skill"
    assert skill.recommended_tools == ["workspace.info"]
    assert skill.validation_rules[0].command_name == "tool.list"


def test_skill_loader_rejects_unknown_recommended_tools_and_emits_event():
    sink = TestEventSink()
    loader = SkillLoader(event_bus=EventBus([sink]), turn_id="test")
    data = {**_skill_mapping(), "recommended_tools": ["unknown.tool"]}

    with pytest.raises(SkillError) as exc:
        loader.load_from_mapping(data)

    assert exc.value.error_code == "skill.unknown_tool"
    assert "skill.rejected" in sink.event_types()


def test_skill_loader_load_from_json_file_loads_one_skill(tmp_path):
    path = tmp_path / "skill.json"
    path.write_text(json.dumps(_skill_mapping("one")), encoding="utf-8")

    skill = SkillLoader().load_from_json_file(path)

    assert not isinstance(skill, list)
    assert skill.name == "one"


def test_skill_loader_load_from_json_file_loads_list_of_skills(tmp_path):
    path = tmp_path / "skills.json"
    path.write_text(
        json.dumps([_skill_mapping("one"), _skill_mapping("two")]),
        encoding="utf-8",
    )

    skills = SkillLoader().load_from_json_file(path)

    assert isinstance(skills, list)
    assert [skill.name for skill in skills] == ["one", "two"]


def test_skill_loader_load_from_directory_loads_multiple_json_files(tmp_path):
    (tmp_path / "one.json").write_text(json.dumps(_skill_mapping("one")), encoding="utf-8")
    (tmp_path / "two.json").write_text(json.dumps(_skill_mapping("two")), encoding="utf-8")

    skills = SkillLoader().load_from_directory(tmp_path)

    assert [skill.name for skill in skills] == ["one", "two"]


def test_skill_loader_rejects_duplicate_skill_names(tmp_path):
    path = tmp_path / "skills.json"
    path.write_text(
        json.dumps([_skill_mapping("same"), _skill_mapping("same")]),
        encoding="utf-8",
    )

    with pytest.raises(SkillError) as exc:
        SkillLoader().load_from_json_file(path)

    assert exc.value.error_code == "skill.duplicate"


def test_skill_loader_does_not_write_project_files(tmp_path):
    before = {path.name for path in tmp_path.iterdir()}

    SkillLoader().load_from_mapping(_skill_mapping())

    assert {path.name for path in tmp_path.iterdir()} == before
