from __future__ import annotations


class ReportError(RuntimeError):
    def __init__(self, message: str, *, error_code: str = "report.error") -> None:
        super().__init__(message)
        self.error_code = error_code
