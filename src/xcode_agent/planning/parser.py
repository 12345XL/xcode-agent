from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

from xcode_agent.agent.parser import DEFAULT_ALLOWED_COMMANDS
from xcode_agent.planning.errors import PlanningError
from xcode_agent.planning.models import ALLOWED_PLAN_STEP_KINDS, TaskPlan

DISALLOWED_TOOL_NAMES = {
    "shell",
    "bash",
    "powershell",
    "cmd",
    "terminal",
    "run.shell",
    "run.bash",
    "run.powershell",
    "arbitrary.command",
}

DIRECT_WRITE_PHRASES = {
    "directly write file",
    "write file directly",
    "direct write",
    "bypass patch",
    "skip patch",
    "edit file without patch",
    "modify file directly",
    "overwrite file directly",
    "save changes directly",
    "shell echo > file",
    "sed -i",
    "perl -pi",
    "直接写文件",
    "绕过 patch",
    "不走 patch",
    "跳过 patch",
    "直接修改文件",
    "直接覆盖文件",
    "使用 open 写入",
    "使用 write_text",
}

DIRECT_WRITE_REGEXES = [
    re.compile(r"\bopen\s*\([^)]*,\s*['\"]w['\"]", re.IGNORECASE),
    re.compile(r"\bpath\.write_text\b", re.IGNORECASE),
    re.compile(r"\bwrite_text\s*\(", re.IGNORECASE),
    re.compile(r"\becho\b.+>\s*\S+", re.IGNORECASE),
    re.compile(r"\bsed\s+-i\b", re.IGNORECASE),
    re.compile(r"\bperl\s+-pi\b", re.IGNORECASE),
]


class PlanParser:
    def __init__(self, allowed_commands: Iterable[str] | None = None) -> None:
        self.allowed_commands = set(allowed_commands or DEFAULT_ALLOWED_COMMANDS)

    def parse(self, text: str, *, task_id: str) -> TaskPlan:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PlanningError(
                "Plan output must be valid JSON.",
                error_code="planning.plan_parse_failed",
            ) from exc

        if not isinstance(payload, dict):
            raise PlanningError(
                "Plan output must be a JSON object.",
                error_code="planning.invalid_plan",
            )

        goal = payload.get("goal")
        if not isinstance(goal, str) or not goal.strip():
            raise PlanningError(
                "Plan requires a non-empty goal.",
                error_code="planning.invalid_plan",
            )
        self._reject_direct_write_intent(goal)

        steps = payload.get("steps")
        if not isinstance(steps, list):
            raise PlanningError("Plan steps must be a list.", error_code="planning.invalid_plan")
        if not steps:
            raise PlanningError(
                "Plan must include at least one step.",
                error_code="planning.empty_plan",
            )

        step_specs = [self._parse_step(index, step) for index, step in enumerate(steps, start=1)]
        self._validate_dag(step_specs)
        metadata_payload = payload.get("metadata", {})
        if isinstance(metadata_payload, Mapping):
            self._reject_direct_write_in_metadata(metadata_payload)
        return TaskPlan.from_parts(
            task_id=task_id,
            goal=goal.strip(),
            step_specs=step_specs,
            metadata=dict(metadata_payload) if isinstance(metadata_payload, dict) else {},
        )

    def _parse_step(self, index: int, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise PlanningError(
                f"Plan step {index} must be a JSON object.",
                error_code="planning.invalid_step",
            )
        kind = payload.get("kind")
        if not isinstance(kind, str) or kind not in ALLOWED_PLAN_STEP_KINDS:
            raise PlanningError(
                f"Plan step {index} has unsupported kind.",
                error_code="planning.invalid_step",
            )
        description = payload.get("description")
        if not isinstance(description, str) or not description.strip():
            raise PlanningError(
                f"Plan step {index} requires description.",
                error_code="planning.invalid_step",
            )
        if "args" in payload and not isinstance(payload["args"], dict):
            raise PlanningError(
                f"Plan step {index} args must be an object when present.",
                error_code="planning.invalid_step",
            )
        self._reject_direct_write_intent(description)
        rationale = payload.get("rationale")
        if isinstance(rationale, str):
            self._reject_direct_write_intent(rationale)
        suggested_tools = self._string_list(
            payload.get("suggested_tools"),
            index,
            "suggested_tools",
        )
        for tool_name in suggested_tools:
            self._validate_tool(tool_name, index)
        raw_metadata = payload.get("metadata", {})
        metadata = dict(raw_metadata) if isinstance(raw_metadata, dict) else {}
        metadata["depends_on_declared"] = "depends_on" in payload
        parsed = {
            "kind": kind,
            "description": description.strip(),
            "step_key": self._step_key(payload, index),
            "depends_on": self._string_list(
                payload.get("depends_on", []),
                index,
                "depends_on",
            ),
            "suggested_tools": suggested_tools,
            "required_context": self._string_list(
                payload.get("required_context", []),
                index,
                "required_context",
            ),
            "success_criteria": self._string_list(
                payload.get("success_criteria", []),
                index,
                "success_criteria",
            ),
            "metadata": metadata,
        }
        for criterion in parsed["success_criteria"]:
            self._reject_direct_write_intent(criterion)
        self._reject_direct_write_in_metadata(parsed["metadata"])
        return parsed

    def _step_key(self, payload: dict[str, Any], index: int) -> str:
        raw_key = payload.get("key", payload.get("step_key", f"step_{index}"))
        if not isinstance(raw_key, str) or not raw_key.strip():
            raise PlanningError(
                f"Plan step {index} requires a non-empty key when provided.",
                error_code="planning.invalid_step",
            )
        key = raw_key.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
            raise PlanningError(
                f"Plan step {index} key contains unsupported characters.",
                error_code="planning.invalid_step",
            )
        return key

    def _string_list(self, value: Any, step_index: int, field_name: str) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise PlanningError(
                f"Plan step {step_index} {field_name} must be list[str].",
                error_code="planning.invalid_step",
            )
        return [item for item in value if item]

    def _validate_tool(self, tool_name: str, step_index: int) -> None:
        normalized = tool_name.strip().lower()
        if normalized in DISALLOWED_TOOL_NAMES or normalized.startswith(("shell.", "bash.")):
            raise PlanningError(
                f"Plan step {step_index} uses disallowed tool: {tool_name}",
                error_code="planning.disallowed_tool",
            )
        if tool_name not in self.allowed_commands:
            raise PlanningError(
                f"Plan step {step_index} references unknown command: {tool_name}",
                error_code="planning.disallowed_tool",
            )

    def _validate_dag(self, step_specs: list[dict[str, Any]]) -> None:
        keys: list[str] = [str(step["step_key"]) for step in step_specs]
        if len(keys) != len(set(keys)):
            raise PlanningError(
                "Plan step keys must be unique.",
                error_code="planning.dag_duplicate_key",
            )

        seen: set[str] = set()
        known = set(keys)
        for step in step_specs:
            key = str(step["step_key"])
            depends_on = list(step.get("depends_on", []))
            for dependency in depends_on:
                if dependency == key:
                    raise PlanningError(
                        f"Plan step {key} cannot depend on itself.",
                        error_code="planning.dag_self_dependency",
                    )
                if dependency not in known:
                    raise PlanningError(
                        f"Plan step {key} depends on unknown step: {dependency}",
                        error_code="planning.dag_unknown_dependency",
                    )
                if dependency not in seen:
                    raise PlanningError(
                        f"Plan step {key} depends on a later step: {dependency}",
                        error_code="planning.dag_forward_dependency",
                    )
            seen.add(key)

        visiting: set[str] = set()
        visited: set[str] = set()
        dependencies = {
            str(step["step_key"]): list(step.get("depends_on", []))
            for step in step_specs
        }

        def visit(key: str) -> None:
            if key in visited:
                return
            if key in visiting:
                raise PlanningError(
                    "Plan dependency graph contains a cycle.",
                    error_code="planning.dag_cycle",
                )
            visiting.add(key)
            for dependency in dependencies[key]:
                visit(dependency)
            visiting.remove(key)
            visited.add(key)

        for key in keys:
            visit(key)

    def _reject_direct_write_intent(self, text: str) -> None:
        normalized = " ".join(text.lower().split())
        for phrase in DIRECT_WRITE_PHRASES:
            if phrase in normalized:
                raise PlanningError(
                    f"Plan attempts to bypass patch flow: {phrase}",
                    error_code="planning.direct_write_forbidden",
                )
        for regex in DIRECT_WRITE_REGEXES:
            if regex.search(text):
                raise PlanningError(
                    "Plan attempts to directly write project files.",
                    error_code="planning.direct_write_forbidden",
                )

    def _reject_direct_write_in_metadata(self, value: Any) -> None:
        if isinstance(value, str):
            self._reject_direct_write_intent(value)
            return
        if isinstance(value, Mapping):
            for child in value.values():
                self._reject_direct_write_in_metadata(child)
            return
        if isinstance(value, list):
            for child in value:
                self._reject_direct_write_in_metadata(child)
