from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from xcode_agent.core.ids import new_id


@dataclass(frozen=True)
class LLMToolCall:
    tool_call_id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_assistant_tool_call(self) -> dict[str, Any]:
        return {
            "id": self.tool_call_id,
            "type": "function",
            "function": {
                "name": self.name,
                "arguments": self.raw_arguments,
            },
        }


@dataclass(frozen=True)
class LLMMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        if self.role == "tool":
            tool_call_id = self.metadata.get("tool_call_id")
            if isinstance(tool_call_id, str) and tool_call_id:
                return {
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": self.content,
                }
            return {"role": "user", "content": f"Tool observation:\n{self.content}"}

        data: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.role == "assistant":
            for key in ("reasoning_content", "reasoning"):
                value = self.metadata.get(key)
                if isinstance(value, str) and value:
                    data[key] = value
            tool_calls = self.metadata.get("tool_calls")
            if isinstance(tool_calls, list) and tool_calls:
                data["tool_calls"] = tool_calls
                if not self.content:
                    data["content"] = None
        return data


@dataclass(frozen=True)
class LLMRequest:
    request_id: str
    messages: list[LLMMessage]
    model: str | None = None
    temperature: float = 0.0
    max_output_tokens: int | None = None
    tools: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.0,
        max_output_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> LLMRequest:
        return cls(
            request_id=new_id("llmreq"),
            messages=messages,
            model=model,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            tools=tools or [],
            metadata=metadata or {},
        )


@dataclass(frozen=True)
class LLMResponse:
    response_id: str
    content: str
    model: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_text(
        cls,
        content: str,
        *,
        model: str | None = None,
        usage: dict[str, Any] | None = None,
        tool_calls: list[LLMToolCall] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> LLMResponse:
        return cls(
            response_id=new_id("llmres"),
            content=content,
            model=model,
            usage=usage or {},
            tool_calls=tool_calls or [],
            metadata=metadata or {},
        )
