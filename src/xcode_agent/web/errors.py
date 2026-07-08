from __future__ import annotations


class WebError(Exception):
    def __init__(self, message: str, *, error_code: str = "web.error") -> None:
        super().__init__(message)
        self.error_code = error_code

