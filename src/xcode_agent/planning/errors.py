from __future__ import annotations


class PlanningError(Exception):
    def __init__(self, message: str, *, error_code: str = "planning.error") -> None:
        super().__init__(message)
        self.error_code = error_code
