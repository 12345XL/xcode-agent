from __future__ import annotations


class RecoveryError(RuntimeError):
    def __init__(self, message: str, *, error_code: str = "recovery.error") -> None:
        super().__init__(message)
        self.error_code = error_code
