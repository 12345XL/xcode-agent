from xcode_agent.workspace.workspace import Workspace


def test_workspace_init_creates_layout(tmp_path):
    ws = Workspace.init(tmp_path)
    assert ws.layout.state_dir.exists()
    assert ws.layout.traces_dir.exists()
    assert ws.layout.config_path.exists()
    assert ws.info()["root"] == str(tmp_path.resolve())
