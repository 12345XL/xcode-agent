from __future__ import annotations


class PlatformAPIError(Exception):
    def __init__(self, message: str, *, error_code: str = "platform_api.error") -> None:
        super().__init__(message)
        self.error_code = error_code

