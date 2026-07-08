from xcode_agent.reports.redaction import REDACTED, redact_value


def test_run_report_redacts_secret_keys_and_authorization_headers():
    redacted = redact_value(
        {
            "api_key": "sk-secret1234567890",
            "headers": {"Authorization": "Bearer secret-token-value"},
            "message": "token Bearer another-secret",
        }
    )

    assert redacted["api_key"] == REDACTED
    assert redacted["headers"]["Authorization"] == REDACTED
    assert "Bearer secret-token-value" not in str(redacted)
    assert REDACTED in redacted["message"]
