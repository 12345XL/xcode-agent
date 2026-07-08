import pytest

from xcode_agent.web.errors import WebError
from xcode_agent.web.policy import WebPolicy


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1",
        "http://localhost:8000",
        "http://10.0.0.1",
        "http://172.16.0.1",
        "http://192.168.1.10",
        "http://169.254.1.1",
        "file:///etc/passwd",
        "ftp://example.com/file.txt",
    ],
)
def test_web_policy_denies_private_and_unsupported_urls(url):
    with pytest.raises(WebError):
        WebPolicy().validate_url(url)


def test_web_policy_allows_and_blocks_domains():
    policy = WebPolicy()

    assert policy.validate_url("https://docs.example.com/page", allowed_domains=["example.com"])

    with pytest.raises(WebError) as exc:
        policy.validate_url("https://other.test/page", allowed_domains=["example.com"])
    assert exc.value.error_code == "web.fetch.url_not_allowed"

    with pytest.raises(WebError) as exc:
        policy.validate_url("https://docs.example.com/page", blocked_domains=["example.com"])
    assert exc.value.error_code == "web.fetch.url_not_allowed"


def test_web_policy_redacts_query_and_url_secrets():
    policy = WebPolicy()

    assert "sk-secret" not in policy.redact_query("find sk-secret1234567890 docs")
    redacted_url = policy.redact_url("https://example.com/search?api_key=secret-value&q=docs")

    assert "secret-value" not in redacted_url
    assert "api_key=%5BREDACTED%5D" in redacted_url

