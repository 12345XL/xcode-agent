from __future__ import annotations

from typing import Protocol

import keyring
from keyring.errors import KeyringError

CREDENTIAL_SERVICE = "xcode-agent"


class CredentialStoreError(RuntimeError):
    pass


class CredentialStore(Protocol):
    def get_api_key(self, key_name: str) -> str | None: ...

    def set_api_key(self, key_name: str, value: str) -> None: ...

    def delete_api_key(self, key_name: str) -> bool: ...


class SystemCredentialStore:
    """Store API keys in the operating system's credential manager."""

    def __init__(self, backend=None, *, service_name: str = CREDENTIAL_SERVICE) -> None:
        self.backend = backend or keyring
        self.service_name = service_name

    def get_api_key(self, key_name: str) -> str | None:
        try:
            value = self.backend.get_password(self.service_name, key_name)
        except KeyringError as exc:
            raise CredentialStoreError(
                f"Could not read the system credential store: {exc}"
            ) from exc
        return value or None

    def set_api_key(self, key_name: str, value: str) -> None:
        if not value:
            raise ValueError("API key cannot be empty")
        try:
            self.backend.set_password(self.service_name, key_name, value)
        except KeyringError as exc:
            raise CredentialStoreError(
                f"Could not write the system credential store: {exc}"
            ) from exc

    def delete_api_key(self, key_name: str) -> bool:
        if self.get_api_key(key_name) is None:
            return False
        try:
            self.backend.delete_password(self.service_name, key_name)
        except KeyringError as exc:
            raise CredentialStoreError(
                f"Could not delete from the system credential store: {exc}"
            ) from exc
        return True
