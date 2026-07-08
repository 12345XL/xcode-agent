from __future__ import annotations


class ExternalToolError(Exception):
    def __init__(self, message: str, *, error_code: str = "external_tool.error") -> None:
        super().__init__(message)
        self.error_code = error_code

