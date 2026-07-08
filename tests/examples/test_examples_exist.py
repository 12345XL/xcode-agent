import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_ROOT = ROOT / "examples"
DEMO_NAMES = [
    "broken_pytest_project",
    "ruff_cleanup_project",
    "docs_update_project",
    "patch_approval_project",
]


def test_examples_directory_and_demo_files_exist():
    assert EXAMPLES_ROOT.is_dir()
    assert (EXAMPLES_ROOT / "README.md").is_file()

    for name in DEMO_NAMES:
        demo = EXAMPLES_ROOT / name
        assert (demo / "README.md").is_file()
        assert (demo / "run_demo.md").is_file()
        assert (demo / "eval.json").is_file()
        assert (demo / "initial_state").is_dir()
        assert (demo / "expected_result").is_dir()


def test_each_demo_readme_contains_required_sections():
    required_phrases = [
        "What This Demo Shows",
        "Initial Problem",
        "How To Run",
        "Expected Patch",
        "How To Approve",
        "How To Verify",
    ]

    for name in DEMO_NAMES:
        readme = (EXAMPLES_ROOT / name / "README.md").read_text(encoding="utf-8")
        for phrase in required_phrases:
            assert phrase in readme


def test_demo_eval_files_are_fake_model_smokes_without_fixtures():
    for name in DEMO_NAMES:
        data = json.loads((EXAMPLES_ROOT / name / "eval.json").read_text(encoding="utf-8"))
        assert data["cases"]
        for case in data["cases"]:
            assert case["assertions"] == [
                "final_status_ok",
                "plan_created",
                "context_budget_respected",
            ]
            assert "workspace_fixture" not in case


def test_examples_do_not_contain_runtime_state_directories():
    forbidden = {".xcode", ".xcode-agent", ".pytest_cache", ".ruff_cache"}

    state_dirs = [
        path
        for path in EXAMPLES_ROOT.rglob("*")
        if path.is_dir() and path.name in forbidden
    ]

    assert state_dirs == []
