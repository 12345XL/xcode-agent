from __future__ import annotations

from typing import Protocol

from xcode_agent.llm.messages import LLMRequest, LLMResponse


class LLMClient(Protocol):
    def complete(self, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError
