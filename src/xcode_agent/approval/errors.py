from __future__ import annotations


class ApprovalError(Exception):
    def __init__(self, message: str, *, error_code: str = "approval.error") -> None:
        super().__init__(message)
        self.error_code = error_code

