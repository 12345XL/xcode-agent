from __future__ import annotations


class SkillError(Exception):
    def __init__(self, message: str, *, error_code: str = "skill.error") -> None:
        super().__init__(message)
        self.error_code = error_code
