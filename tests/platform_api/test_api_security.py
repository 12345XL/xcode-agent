from pathlib import Path

import pytest

from xcode_agent.platform import PlatformConfig
from xcode_agent.platform_api import LocalPlatformAPI
from xcode_agent.platform_api.errors import PlatformAPIError
from xcode_agent.platform_api.server import LocalPlatformServer


class _FakeRunResult:
    run_id = "run_fake"
    status = "ok"

    def to_dict(self):
        return {"run_id": self.run_id, "status": self.status}


def test_platform_api_rejects_remote_config(tmp_path):
    with pytest.raises(PlatformAPIError) as exc:
        LocalPlatformAPI(
            root=tmp_path,
            config=PlatformConfig(api={"host": "0.0.0.0", "allow_remote": True}),
        )

    assert exc.value.error_code == "platform_api.remote_forbidden"


def test_platform_api_server_rejects_remote_host(tmp_path):
    api = LocalPlatformAPI(root=tmp_path)

    with pytest.raises(PlatformAPIError) as exc:
        LocalPlatformServer(api, host="192.0.2.1")

    assert exc.value.error_code == "platform_api.remote_forbidden"


def test_unknown_route_returns_dotted_error(tmp_path):
    api = LocalPlatformAPI(root=tmp_path)

    response = api.handle("GET", "/missing")

    assert response.ok is False
    assert response.metadata["error_code"] == "platform_api.route_not_found"


def test_arbitrary_file_read_route_does_not_exist(tmp_path):
    api = LocalPlatformAPI(root=tmp_path)

    response = api.handle("GET", "/files/../../secret.txt")

    assert response.ok is False
    assert response.metadata["error_code"] == "platform_api.route_not_found"


def test_run_creation_delegates_to_agent_runtime(monkeypatch, tmp_path):
    calls = []

    class FakeAgentRuntime:
        def __init__(self, **kwargs):
            calls.append(("init", kwargs))

        def run_planned(self, task, *, workspace, cwd):
            calls.append(("run_planned", task, workspace, cwd))
            return _FakeRunResult()

    import xcode_agent.platform_api.routes as routes_module

    monkeypatch.setattr(routes_module, "AgentRuntime", FakeAgentRuntime)
    api = LocalPlatformAPI(root=tmp_path)

    response = api.handle("POST", "/runs", {"task": "Inspect", "workspace": str(tmp_path)})

    assert response.ok is True
    assert calls[0][0] == "init"
    assert calls[1][0] == "run_planned"


def test_patch_approval_delegates_to_session_runtime(monkeypatch, tmp_path):
    calls = []

    class FakeToolResult:
        def __init__(self, name, ok=True):
            self.name = name
            self.ok = ok
            self.content = {"patch_id": "patch_1", "status": "ok"}
            self.metadata = {}

    class FakeSessionRuntime:
        def __init__(self, *args, **kwargs):
            return None

        def run(self, command_name, user_input=None, **kwargs):
            calls.append((command_name, user_input, kwargs))
            return FakeToolResult(command_name)

    import xcode_agent.platform_api.routes as routes_module

    monkeypatch.setattr(routes_module, "SessionRuntime", FakeSessionRuntime)
    api = LocalPlatformAPI(root=tmp_path)

    response = api.handle(
        "POST",
        "/patches/patch_1/approve",
        {"workspace": str(tmp_path), "apply": True},
    )

    assert response.ok is True
    assert [call[0] for call in calls] == ["patch.preview", "patch.apply"]


def test_platform_api_does_not_import_patch_transaction_or_write_workspace():
    source_root = Path("src/xcode_agent/platform_api")
    combined = "\n".join(
        path.read_text(encoding="utf-8")
        for path in source_root.glob("*.py")
        if path.name != "__init__.py"
    )

    assert "PatchTransaction" not in combined
    assert "write_text(" not in combined
    assert "open(" not in combined
