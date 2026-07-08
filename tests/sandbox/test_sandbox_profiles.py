from xcode_agent.sandbox import default_sandbox_profiles, sandbox_allows_command


def test_read_only_profile_rejects_write_like_commands():
    profile = default_sandbox_profiles()["read_only"]

    allowed, error_code = sandbox_allows_command(profile, ["rm", "file.txt"])

    assert allowed is False
    assert error_code == "sandbox.read_only_violation"


def test_test_runner_profile_is_offline():
    profile = default_sandbox_profiles()["test_runner"]

    assert profile.allow_network is False
    assert profile.timeout_seconds == 180

