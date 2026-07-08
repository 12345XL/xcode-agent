from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from xcode_agent.agent.actions import AgentAction
from xcode_agent.agent.errors import AgentActionParseError
from xcode_agent.core.ids import new_id

DEFAULT_ALLOWED_COMMANDS = {
    "workspace.info",
    "tool.list",
    "patch.create",
    "patch.preview",
    "patch.apply",
    "patch.rollback",
    "git.diff",
    "run.compileall",
    "run.pytest",
    "run.ruff",
    "web.search",
    "web.fetch",
}


class AgentActionParser:
    def __init__(self, allowed_commands: Iterable[str] | None = None) -> None:
        self.allowed_commands = set(allowed_commands or DEFAULT_ALLOWED_COMMANDS)

    def parse(self, text: str) -> AgentAction:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AgentActionParseError("LLM output must be valid JSON") from exc

        if not isinstance(payload, dict):
            raise AgentActionParseError("LLM output must be a JSON object")

        action_type = payload.get("type")
        if action_type == "finish":
            return self._parse_finish(payload)
        if action_type == "call_tool":
            return self._parse_call_tool(payload)
        if action_type == "ask_user":
            return self._parse_ask_user(payload)
        raise AgentActionParseError(f"Unsupported action type: {action_type}")

    def _parse_finish(self, payload: dict[str, Any]) -> AgentAction:
        final_message = payload.get("final_message")
        if not isinstance(final_message, str) or not final_message:
            raise AgentActionParseError("finish action requires final_message")
        return AgentAction.finish(
            final_message,
            rationale=self._optional_string(payload, "rationale"),
            metadata={"raw": payload},
        )

    def _parse_call_tool(self, payload: dict[str, Any]) -> AgentAction:
        command_name = payload.get("command_name")
        if not isinstance(command_name, str) or not command_name:
            raise AgentActionParseError("call_tool action requires command_name")
        if command_name not in self.allowed_commands:
            raise AgentActionParseError(f"Command is not allowed for agent use: {command_name}")
        args = payload.get("args", {})
        if not isinstance(args, dict):
            raise AgentActionParseError("call_tool args must be an object")
        return AgentAction.call_tool(
            command_name,
            args,
            rationale=self._optional_string(payload, "rationale"),
            metadata={"raw": payload},
        )

    def _parse_ask_user(self, payload: dict[str, Any]) -> AgentAction:
        args = payload.get("args", {})
        if not isinstance(args, dict):
            raise AgentActionParseError("ask_user args must be an object")
        message = args.get("message")
        if not isinstance(message, str) or not message:
            raise AgentActionParseError("ask_user action requires args.message")
        return AgentAction(
            action_id=str(payload.get("action_id") or new_id("act")),
            type="ask_user",
            args=args,
            rationale=self._optional_string(payload, "rationale"),
            metadata={"raw": payload},
        )

    def _optional_string(self, payload: dict[str, Any], key: str) -> str:
        value = payload.get(key, "")
        if value is None:
            return ""
        if not isinstance(value, str):
            raise AgentActionParseError(f"{key} must be a string")
        return value
