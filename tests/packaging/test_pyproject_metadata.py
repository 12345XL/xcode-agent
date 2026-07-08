import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_pyproject_has_open_source_mvp_metadata():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]

    assert project["name"] == "xcode-agent"
    assert project["version"] == "0.1.0"
    assert project["requires-python"] == ">=3.12"
    assert "xcode-agent" in data["project"]["scripts"]
    assert data["project"]["scripts"]["xcode-agent"] == "xcode_agent.cli:main"


def test_readme_install_commands_match_package_entrypoint():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "python -m pip install -e .[dev]" in readme
    assert "xcode-agent --version" in readme
