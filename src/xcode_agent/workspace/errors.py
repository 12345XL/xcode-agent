from __future__ import annotations


class WorkspaceManagerError(Exception):
    def __init__(self, message: str, *, error_code: str = "workspace.manager_error") -> None:
        super().__init__(message)
        self.error_code = error_code

