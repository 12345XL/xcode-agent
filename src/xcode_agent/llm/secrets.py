from __future__ import annotations

import os
from collections.abc import Mapping

from xcode_agent.llm.credentials import CredentialStore, CredentialStoreError, SystemCredentialStore
from xcode_agent.llm.errors import LLMAPIKeyMissingError

REDACTED = "<redacted>"


class SecretResolver:
    def __init__(
        self,
        env: Mapping[str, str] | None = None,
        *,
        credential_store: CredentialStore | None = None,
    ) -> None:
        self.env = os.environ if env is None else env
        self.credential_store = (
            SystemCredentialStore()
            if env is None and credential_store is None
            else credential_store
        )

    def resolve_api_key(self, profile) -> str | None:
        if profile.api_key_env is None:
            return None
        value = self.env.get(profile.api_key_env)
        if value:
            return value
        if self.credential_store is None:
            return None
        try:
            return self.credential_store.get_api_key(profile.api_key_env)
        except CredentialStoreError:
            return None

    def require_api_key(self, profile) -> str:
        api_key = self.resolve_api_key(profile)
        if api_key is None:
            raise LLMAPIKeyMissingError(
                f"API key is not configured: {profile.api_key_env}",
                error_code="llm.api_key_missing",
            )
        return api_key


def redact_text(text: str, secrets: list[str | None]) -> str:
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, REDACTED)
    return redacted


def redact_mapping(value):
    if isinstance(value, dict):
        return {
            key: (REDACTED if _looks_secret_key(str(key)) else redact_mapping(child))
            for key, child in value.items()
        }
    if isinstance(value, list | tuple):
        return [redact_mapping(child) for child in value]
    return value


def _looks_secret_key(key: str) -> bool:
    normalized = key.lower()
    return normalized in {"api_key", "authorization"} or normalized.endswith("_api_key")
