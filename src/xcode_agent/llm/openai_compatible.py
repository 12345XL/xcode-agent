from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Any, Protocol

from xcode_agent.llm.errors import (
    LLMError,
    LLMRateLimitError,
    LLMRequestError,
    LLMResponseError,
    LLMTimeoutError,
)
from xcode_agent.llm.messages import LLMRequest, LLMResponse, LLMToolCall
from xcode_agent.llm.profiles import ModelProfile
from xcode_agent.llm.secrets import SecretResolver, redact_mapping, redact_text
from xcode_agent.llm.usage import LLMUsage


class LLMTransport(Protocol):
    def post_chat_completion(
        self,
        request: dict[str, Any],
        *,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        raise NotImplementedError


class UrllibLLMTransport:
    def __init__(self, *, base_url: str, api_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def post_chat_completion(
        self,
        request: dict[str, Any],
        *,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        http_request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(request).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(http_request, timeout=timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except TimeoutError as exc:
            raise LLMTimeoutError("LLM request timed out.", error_code="llm.timeout") from exc
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise LLMRateLimitError(
                    "LLM provider rate limit exceeded.",
                    error_code="llm.rate_limited",
                ) from exc
            body = self._read_error_body(exc)
            detail = f" Response body: {body}" if body else ""
            raise LLMRequestError(
                f"LLM provider request failed with HTTP {exc.code}.{detail}",
                error_code="llm.request_failed",
            ) from exc
        except urllib.error.URLError as exc:
            raise LLMRequestError(str(exc), error_code="llm.request_failed") from exc
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMResponseError(
                "OpenAI-compatible response was not valid JSON.",
                error_code="llm.invalid_response",
            ) from exc

    def _read_error_body(self, exc: urllib.error.HTTPError) -> str:
        try:
            body = exc.read().decode("utf-8", errors="replace").strip()
        except Exception:
            return ""
        if len(body) > 500:
            body = body[:500] + "...[trimmed]"
        return redact_text(body, [self.api_key])


class OpenAICompatibleLLMClient:
    def __init__(
        self,
        *,
        profile: ModelProfile | None = None,
        transport: LLMTransport | None = None,
        secret_resolver: SecretResolver | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout_seconds: int = 60,
        max_retries: int | None = None,
    ) -> None:
        source = os.environ if env is None else env
        self.profile = (
            profile
            or ModelProfile(
                name="env",
                provider="openai-compatible",
                model=model or source.get("XCODE_AGENT_LLM_MODEL") or "gpt-4.1-mini",
                base_url=base_url
                or source.get("XCODE_AGENT_LLM_BASE_URL")
                or "https://api.openai.com/v1",
                api_key_env="XCODE_AGENT_LLM_API_KEY",
                timeout_seconds=timeout_seconds,
                max_retries=0 if max_retries is None else max_retries,
                temperature=0.0,
            )
        ).validate()
        self._api_key_override = api_key
        self.secret_resolver = secret_resolver or SecretResolver(env)
        self.transport = transport

    def complete(self, request: LLMRequest) -> LLMResponse:
        api_key = self._api_key_override or self.secret_resolver.require_api_key(self.profile)
        transport = self.transport or UrllibLLMTransport(
            base_url=str(self.profile.base_url),
            api_key=api_key,
        )
        payload = self._build_payload(request)
        last_error: LLMError | None = None
        for _attempt in range(self.profile.max_retries + 1):
            try:
                data = transport.post_chat_completion(
                    payload,
                    timeout_seconds=self.profile.timeout_seconds,
                )
                return self._response_from_data(data, request)
            except LLMError as exc:
                last_error = self._redacted_error(exc, api_key)
                if isinstance(last_error, LLMRateLimitError | LLMTimeoutError | LLMRequestError):
                    continue
                raise last_error from exc
            except Exception as exc:
                last_error = LLMRequestError(
                    redact_text(str(exc), [api_key]),
                    error_code="llm.request_failed",
                )
                continue
        assert last_error is not None
        raise last_error

    def _build_payload(self, request: LLMRequest) -> dict[str, Any]:
        model = request.model or self.profile.model
        payload: dict[str, Any] = {
            "model": model,
            "messages": [message.to_dict() for message in request.messages],
            "temperature": self.profile.temperature,
        }
        if request.max_output_tokens is not None:
            payload["max_tokens"] = request.max_output_tokens
        if request.tools:
            payload["tools"] = request.tools
        return payload

    def _response_from_data(self, data: dict[str, Any], request: LLMRequest) -> LLMResponse:
        safe_data = redact_mapping(data)
        try:
            message = safe_data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMResponseError(
                "OpenAI-compatible response did not include message content.",
                error_code="llm.invalid_response",
            ) from exc
        if not isinstance(message, dict):
            raise LLMResponseError(
                "OpenAI-compatible message must be an object.",
                error_code="llm.invalid_response",
            )
        content = message.get("content") or ""
        if not isinstance(content, str):
            raise LLMResponseError(
                "OpenAI-compatible message content must be a string.",
                error_code="llm.invalid_response",
            )
        tool_calls = self._parse_tool_calls(message)
        usage = LLMUsage.from_mapping(safe_data.get("usage", {})).to_dict()
        reasoning_metadata = self._reasoning_metadata(message)
        return LLMResponse.from_text(
            content,
            model=str(safe_data.get("model", request.model or self.profile.model)),
            usage=usage,
            tool_calls=tool_calls,
            metadata={
                "provider": self.profile.provider,
                "profile": self.profile.name,
                "request_id": request.request_id,
                "usage": usage,
                **reasoning_metadata,
                "assistant_tool_calls": [
                    tool_call.to_assistant_tool_call() for tool_call in tool_calls
                ],
                "native_tool_calls": bool(request.tools),
            },
        )

    def _reasoning_metadata(self, message: dict[str, Any]) -> dict[str, str]:
        metadata: dict[str, str] = {}
        for key in ("reasoning_content", "reasoning"):
            value = message.get(key)
            if isinstance(value, str) and value:
                metadata[key] = value
        return metadata

    def _parse_tool_calls(self, message: dict[str, Any]) -> list[LLMToolCall]:
        raw_tool_calls = message.get("tool_calls") or []
        if not isinstance(raw_tool_calls, list):
            raise LLMResponseError(
                "OpenAI-compatible tool_calls must be a list.",
                error_code="llm.invalid_response",
            )
        tool_calls: list[LLMToolCall] = []
        for index, raw_tool_call in enumerate(raw_tool_calls):
            if not isinstance(raw_tool_call, dict):
                raise LLMResponseError(
                    "OpenAI-compatible tool_call must be an object.",
                    error_code="llm.invalid_response",
                )
            function = raw_tool_call.get("function") or {}
            if not isinstance(function, dict):
                raise LLMResponseError(
                    "OpenAI-compatible tool_call function must be an object.",
                    error_code="llm.invalid_response",
                )
            name = function.get("name")
            if not isinstance(name, str) or not name:
                raise LLMResponseError(
                    "OpenAI-compatible tool_call function name is required.",
                    error_code="llm.invalid_response",
                )
            raw_arguments_value = function.get("arguments")
            if raw_arguments_value is None:
                raw_arguments_value = "{}"
            if isinstance(raw_arguments_value, dict):
                parsed_arguments = raw_arguments_value
                raw_arguments = json.dumps(raw_arguments_value, ensure_ascii=False)
                metadata = {"index": index, "arguments_normalized": True}
            elif isinstance(raw_arguments_value, str):
                raw_arguments = raw_arguments_value
                try:
                    parsed_arguments = json.loads(raw_arguments) if raw_arguments.strip() else {}
                except json.JSONDecodeError as exc:
                    parsed_arguments = {}
                    metadata = {"argument_parse_error": str(exc), "index": index}
                else:
                    metadata = {"index": index}
            else:
                parsed_arguments = {}
                raw_arguments = json.dumps(raw_arguments_value, ensure_ascii=False)
                metadata = {
                    "argument_parse_error": (
                        "tool_call arguments must be a JSON string or object"
                    ),
                    "index": index,
                }
            if not isinstance(parsed_arguments, dict):
                metadata = {
                    **metadata,
                    "argument_parse_error": "tool_call arguments must decode to an object",
                }
                parsed_arguments = {}
            tool_calls.append(
                LLMToolCall(
                    tool_call_id=str(raw_tool_call.get("id") or f"toolcall_{index}"),
                    name=name,
                    arguments=parsed_arguments,
                    raw_arguments=raw_arguments,
                    metadata=metadata,
                )
            )
        return tool_calls

    def _redacted_error(self, exc: LLMError, api_key: str) -> LLMError:
        message = redact_text(str(exc), [api_key])
        return type(exc)(message, error_code=getattr(exc, "error_code", "llm.request_failed"))
