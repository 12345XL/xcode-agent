from __future__ import annotations


class LockError(RuntimeError):
    def __init__(self, message: str, *, error_code: str = "lock.error") -> None:
        super().__init__(message)
        self.error_code = error_code
