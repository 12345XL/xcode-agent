from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from xcode_agent.llm.messages import LLMRequest, LLMResponse

EMPTY_QUEUE_FINISH = (
    '{"type":"finish","final_message":"No more fake responses.",'
    '"rationale":"FakeLLMClient queue is empty."}'
)


class FakeLLMClient:
    def __init__(self, responses: Iterable[str | LLMResponse] | None = None) -> None:
        self._responses = deque(responses or [])
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if not self._responses:
            return LLMResponse.from_text(
                EMPTY_QUEUE_FINISH,
                model=request.model,
                metadata={"fake": True, "empty_queue": True},
            )
        response = self._responses.popleft()
        if isinstance(response, LLMResponse):
            return response
        return LLMResponse.from_text(response, model=request.model, metadata={"fake": True})
