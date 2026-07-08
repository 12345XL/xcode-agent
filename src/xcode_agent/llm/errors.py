from __future__ import annotations


class LLMError(Exception):
    error_code = "llm.failed"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        super().__init__(message)
        if error_code is not None:
            self.error_code = error_code


class LLMConfigurationError(LLMError):
    error_code = "llm.provider_not_configured"


class LLMAPIKeyMissingError(LLMConfigurationError):
    error_code = "llm.api_key_missing"


class LLMResponseError(LLMError):
    error_code = "llm.invalid_response"


class LLMRequestError(LLMError):
    error_code = "llm.request_failed"


class LLMTimeoutError(LLMRequestError):
    error_code = "llm.timeout"


class LLMRateLimitError(LLMRequestError):
    error_code = "llm.rate_limited"
