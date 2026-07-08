import pytest

from xcode_agent.llm import ModelProfile, SecretResolver, redact_mapping, redact_text
from xcode_agent.llm.errors import LLMAPIKeyMissingError


def test_secret_resolver_reads_api_key_from_environment_mapping():
    profile = ModelProfile.default()
    resolver = SecretResolver({"OPENAI_API_KEY": "sk-test-secret"})

    assert resolver.resolve_api_key(profile) == "sk-test-secret"


def test_secret_resolver_reports_missing_key_with_dotted_error_code():
    profile = ModelProfile.default()
    resolver = SecretResolver({})

    with pytest.raises(LLMAPIKeyMissingError) as exc:
        resolver.require_api_key(profile)

    assert exc.value.error_code == "llm.api_key_missing"


def test_secret_resolver_falls_back_to_credential_store():
    profile = ModelProfile.default()

    class StoredKey:
        def get_api_key(self, key_name):
            return "stored-secret" if key_name == "OPENAI_API_KEY" else None

        def set_api_key(self, key_name, value):
            raise AssertionError("not used")

        def delete_api_key(self, key_name):
            raise AssertionError("not used")

    resolver = SecretResolver({}, credential_store=StoredKey())

    assert resolver.resolve_api_key(profile) == "stored-secret"


def test_environment_api_key_takes_priority_over_credential_store():
    profile = ModelProfile.default()

    class StoredKey:
        def get_api_key(self, key_name):
            return "stored-secret"

        def set_api_key(self, key_name, value):
            raise AssertionError("not used")

        def delete_api_key(self, key_name):
            raise AssertionError("not used")

    resolver = SecretResolver(
        {"OPENAI_API_KEY": "environment-secret"},
        credential_store=StoredKey(),
    )

    assert resolver.resolve_api_key(profile) == "environment-secret"


def test_secret_redaction_helpers_hide_known_secret_values():
    secret = "sk-test-phase-f-secret-should-not-leak"

    assert secret not in redact_text(f"provider failed for {secret}", [secret])
    assert redact_mapping({"Authorization": f"Bearer {secret}"}) == {
        "Authorization": "<redacted>"
    }
