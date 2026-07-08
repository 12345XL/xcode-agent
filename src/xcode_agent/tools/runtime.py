from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from typing import Any

from xcode_agent.core.errors import PathSecurityError, ToolPermissionError, ToolValidationError
from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.ids import new_id
from xcode_agent.core.runtime_types import ToolCall, ToolResult
from xcode_agent.policy.decision import Decision
from xcode_agent.policy.hitl import HitlAdapter
from xcode_agent.policy.permission import PermissionPolicy
from xcode_agent.tools.base import ToolContext
from xcode_agent.tools.registry import ToolRegistry
from xcode_agent.tools.schema import validate_schema

_ERROR_CODE_BY_REASON = {
    "permission_denied": "permission.denied",
    "tool_failed": "tool.failed",
    "validation_failed": "validation.failed",
    "timeout": "tool.failed",
}


class ToolRuntime:
    def __init__(
        self,
        registry: ToolRegistry,
        policy: PermissionPolicy | None = None,
        hitl: HitlAdapter | None = None,
        event_stream: EventStream | None = None,
        context: ToolContext | None = None,
        turn_id: str | None = None,
    ) -> None:
        self.registry = registry
        self.policy = policy or PermissionPolicy()
        self.hitl = hitl or HitlAdapter()
        self.event_stream = event_stream
        self.context = context or ToolContext()
        self.turn_id = turn_id

    def run(
        self,
        call: ToolCall | str,
        arguments: dict[str, Any] | None = None,
        *,
        turn_id: str | None = None,
    ) -> ToolResult:
        if isinstance(call, str):
            call = ToolCall(name=call, arguments=arguments or {})
        tool = self.registry.resolve(call.name)
        tool_call_id = call.tool_call_id or new_id("tcall")
        effective_turn_id = turn_id or call.turn_id or self.turn_id

        self._emit(
            "tool.started",
            {"tool": tool.name, "arguments": call.arguments},
            turn_id=effective_turn_id,
            tool_call_id=tool_call_id,
        )

        if tool.metadata.requires_workspace and self.context.workspace is None:
            error = f"Tool requires workspace: {tool.name}"
            self._emit(
                "permission.denied",
                {
                    "tool": tool.name,
                    "reason": "permission_denied",
                    "error_code": "permission.denied",
                    "error": error,
                },
                level="error",
                turn_id=effective_turn_id,
                tool_call_id=tool_call_id,
            )
            return self._failure_result(
                tool.name,
                "permission_denied",
                error,
                tool_call_id,
                effective_turn_id,
            )

        try:
            validate_schema(call.arguments, tool.metadata.input_schema)
            tool.validate_input(call.arguments)
        except ToolValidationError as exc:
            self._emit(
                "tool.validation_failed",
                {
                    "tool": tool.name,
                    "reason": "validation_failed",
                    "error_code": "validation.failed",
                    "error": str(exc),
                },
                level="error",
                turn_id=effective_turn_id,
                tool_call_id=tool_call_id,
            )
            return self._failure_result(
                tool.name,
                "validation_failed",
                str(exc),
                tool_call_id,
                effective_turn_id,
            )

        try:
            decision = self.policy.decide(tool)
            self._emit(
                "permission.decided",
                {"tool": tool.name, "decision": decision.decision.value, "reason": decision.reason},
                turn_id=effective_turn_id,
                tool_call_id=tool_call_id,
            )
            resolved = self.hitl.resolve(decision)
            if resolved.decision != Decision.ALLOW:
                raise ToolPermissionError(resolved.reason)

            result = self._call_with_timeout(tool, call.arguments)
            self._validate_output(result)
            result = self._enforce_result_size(
                result,
                tool.metadata.result_size_limit,
                turn_id=effective_turn_id,
                tool_call_id=tool_call_id,
            )
            result.metadata.setdefault("tool_call_id", tool_call_id)
            if effective_turn_id is not None:
                result.metadata.setdefault("turn_id", effective_turn_id)
            self._emit(
                "tool.finished",
                {"tool": tool.name, "ok": result.ok, "metadata": result.metadata},
                turn_id=effective_turn_id,
                tool_call_id=tool_call_id,
            )
            return result
        except TimeoutError:
            self._emit(
                "tool.timeout",
                {
                    "tool": tool.name,
                    "reason": "timeout",
                    "timeout_seconds": tool.metadata.timeout_seconds,
                },
                level="error",
                turn_id=effective_turn_id,
                tool_call_id=tool_call_id,
            )
            return self._failure_result(
                tool.name,
                "timeout",
                "Tool execution timed out",
                tool_call_id,
                effective_turn_id,
            )
        except ToolValidationError as exc:
            self._emit(
                "validation.failed",
                {
                    "tool": tool.name,
                    "reason": "validation_failed",
                    "error_code": "validation.failed",
                    "error": str(exc),
                },
                level="error",
                turn_id=effective_turn_id,
                tool_call_id=tool_call_id,
            )
            return self._failure_result(
                tool.name,
                "validation_failed",
                str(exc),
                tool_call_id,
                effective_turn_id,
            )
        except Exception as exc:
            denied = isinstance(exc, ToolPermissionError | PathSecurityError)
            reason = "permission_denied" if denied else "tool_failed"
            event_type = "permission.denied" if denied else "tool.failed"
            self._emit(
                event_type,
                {
                    "tool": tool.name,
                    "reason": reason,
                    "error_code": self._error_code_for_reason(reason),
                    "error": str(exc),
                },
                level="error",
                turn_id=effective_turn_id,
                tool_call_id=tool_call_id,
            )
            return self._failure_result(
                tool.name,
                reason,
                str(exc),
                tool_call_id,
                effective_turn_id,
            )

    def _call_with_timeout(self, tool, arguments: dict[str, Any]) -> ToolResult:
        timeout = tool.metadata.timeout_seconds
        if timeout <= 0:
            return tool.call(arguments, self.context)

        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(tool.call, arguments, self.context)
        try:
            result = future.result(timeout=timeout)
        except TimeoutError:
            future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            raise
        except Exception:
            executor.shutdown(wait=True)
            raise
        executor.shutdown(wait=True)
        return result

    def _validate_output(self, result: ToolResult) -> None:
        if not result.ok:
            return
        tool = self.registry.resolve(result.name)
        # Phase A.1 validates the model-facing content when a tool declares an
        # output schema. Most built-in tools still expose flexible metadata.
        validate_schema(result.content, tool.metadata.output_schema)

    def _enforce_result_size(
        self,
        result: ToolResult,
        limit: int,
        *,
        turn_id: str | None,
        tool_call_id: str,
    ) -> ToolResult:
        if limit <= 0:
            return result

        rendered = self._render_size_value(result.content)
        original_size = len(rendered)
        if original_size <= limit:
            result.metadata.setdefault("truncated", False)
            return result

        metadata = {
            **result.metadata,
            "truncated": True,
            "original_size_chars": original_size,
            "limit_chars": limit,
        }
        self._emit(
            "tool.result_truncated",
            {
                "tool": result.name,
                "reason": "result_size_limit",
                "original_size_chars": original_size,
                "limit_chars": limit,
            },
            level="warning",
            turn_id=turn_id,
            tool_call_id=tool_call_id,
        )
        return ToolResult(
            name=result.name,
            ok=result.ok,
            content=self._truncate_content(result.content, limit),
            metadata=metadata,
        )

    def _render_size_value(self, value: Any) -> str:
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    def _truncate_content(self, value: Any, limit: int) -> Any:
        if isinstance(value, str):
            return value[:limit]
        rendered = self._render_size_value(value)
        return {"truncated_preview": rendered[:limit]}

    def _fail(
        self,
        tool_name: str,
        reason: str,
        error: str,
        *,
        turn_id: str | None,
        tool_call_id: str,
    ) -> ToolResult:
        self._emit(
            "tool.failed",
            {"tool": tool_name, "reason": reason, "error": error},
            level="error",
            turn_id=turn_id,
            tool_call_id=tool_call_id,
        )
        return self._failure_result(tool_name, reason, error, tool_call_id, turn_id)

    def _failure_result(
        self,
        tool_name: str,
        reason: str,
        error: str,
        tool_call_id: str,
        turn_id: str | None,
    ) -> ToolResult:
        metadata = {
            "reason": reason,
            "error_code": self._error_code_for_reason(reason),
            "tool_call_id": tool_call_id,
        }
        if turn_id is not None:
            metadata["turn_id"] = turn_id
        return ToolResult(
            name=tool_name,
            ok=False,
            content={"error": error, "reason": reason},
            metadata=metadata,
        )

    def _error_code_for_reason(self, reason: str) -> str:
        return _ERROR_CODE_BY_REASON.get(reason, reason)

    def _emit(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        level: str = "info",
        turn_id: str | None,
        tool_call_id: str,
    ) -> None:
        if self.event_stream is None:
            return
        self.event_stream.emit(
            event_type,
            payload,
            level=level,
            turn_id=turn_id,
            tool_call_id=tool_call_id,
        )
