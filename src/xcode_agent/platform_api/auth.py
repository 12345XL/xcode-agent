from __future__ import annotations

from xcode_agent.platform.config import PlatformConfig
from xcode_agent.platform_api.errors import PlatformAPIError

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def validate_local_only(config: PlatformConfig) -> None:
    if config.api.get("host") != "127.0.0.1" or config.api.get("allow_remote", False):
        raise PlatformAPIError(
            "Platform API v1 is local-only.",
            error_code="platform_api.remote_forbidden",
        )


def validate_local_server_host(host: str, *, allow_remote: bool = False) -> None:
    if allow_remote or host not in LOCAL_HOSTS:
        raise PlatformAPIError(
            "Platform API server is local-only.",
            error_code="platform_api.remote_forbidden",
        )
