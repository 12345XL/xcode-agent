from __future__ import annotations


class ObservabilityError(Exception):
    def __init__(self, message: str, *, error_code: str = "observability.error") -> None:
        super().__init__(message)
        self.error_code = error_code

