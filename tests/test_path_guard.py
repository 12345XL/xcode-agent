import pytest

from xcode_agent.core.errors import PathSecurityError
from xcode_agent.workspace.path_guard import PathGuard


def test_path_guard_allows_inside_root(tmp_path):
    file_path = tmp_path / "README.md"
    file_path.write_text("ok", encoding="utf-8")
    guard = PathGuard(tmp_path)
    assert guard.resolve("README.md") == file_path.resolve()


def test_path_guard_denies_escape(tmp_path):
    guard = PathGuard(tmp_path)
    with pytest.raises(PathSecurityError):
        guard.resolve("../outside.txt")


def test_path_guard_denies_env(tmp_path):
    (tmp_path / ".env").write_text("SECRET=x", encoding="utf-8")
    guard = PathGuard(tmp_path)
    with pytest.raises(PathSecurityError):
        guard.resolve(".env")


def test_path_guard_denies_git(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("x", encoding="utf-8")
    guard = PathGuard(tmp_path)
    with pytest.raises(PathSecurityError):
        guard.resolve(".git/config")
