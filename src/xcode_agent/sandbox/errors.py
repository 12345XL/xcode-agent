from __future__ import annotations


class SandboxError(Exception):
    def __init__(self, message: str, *, error_code: str = "sandbox.error") -> None:
        super().__init__(message)
        self.error_code = error_code

