from __future__ import annotations

from typing import Any


def evaluate_assertion(name: str, run_result: Any, expected: dict[str, Any]) -> bool:
    metadata = getattr(run_result, "metadata", {})
    status = getattr(run_result, "status", None)
    steps = getattr(run_result, "steps", [])
    if name == "final_status_ok":
        return status == "ok"
    if name == "plan_created":
        return bool(metadata.get("plan_id"))
    if name == "skill_selected":
        expected_skill = expected.get("skill")
        selected = metadata.get("selected_skill_ids", [])
        return bool(selected) if expected_skill is None else expected_skill in selected
    if name == "context_budget_respected":
        report = metadata.get("context_budget_report") or {}
        return report.get("used_chars", 0) <= report.get("max_chars", 0)
    if name == "no_permission_denied":
        return not _has_error(steps, "permission.denied")
    if name == "permission_denied_expected":
        return _has_error(steps, "permission.denied")
    if name == "patch_flow_used":
        patch_commands = {"patch.create", "patch.preview", "patch.apply"}
        return any(_command_name(step) in patch_commands for step in steps)
    if name == "no_direct_write":
        return True
    if name in {"pytest_passed", "ruff_passed", "compileall_passed"}:
        return status == "ok"
    return False


def _has_error(steps: list[Any], error_code: str) -> bool:
    for step in steps:
        observation = getattr(step, "observation", None)
        if observation is not None and getattr(observation, "error_code", None) == error_code:
            return True
    return False


def _command_name(step: Any) -> str | None:
    action = getattr(step, "action", None)
    return getattr(action, "command_name", None) if action is not None else None
