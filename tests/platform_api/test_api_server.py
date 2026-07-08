import pytest

from xcode_agent.platform_api import LocalPlatformAPI, LocalPlatformServer
from xcode_agent.platform_api.errors import PlatformAPIError


def test_local_platform_server_has_local_start_surface(tmp_path):
    api = LocalPlatformAPI(root=tmp_path)
    server = LocalPlatformServer(api)

    assert server.host == "127.0.0.1"
    assert server.port == 8765


def test_local_platform_server_rejects_remote_host(tmp_path):
    api = LocalPlatformAPI(root=tmp_path)

    with pytest.raises(PlatformAPIError) as exc:
        LocalPlatformServer(api, host="0.0.0.0")

    assert exc.value.error_code == "platform_api.remote_forbidden"
