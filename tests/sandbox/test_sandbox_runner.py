import sys

from xcode_agent.sandbox import LocalSandboxRunner, SandboxRunRequest, default_sandbox_profiles


def test_local_sandbox_runner_runs_allowed_command(tmp_path):
    request = SandboxRunRequest(
        command=[sys.executable, "-c", "print('ok')"],
        cwd=tmp_path,
        profile=default_sandbox_profiles()["test_runner"],
    )

    result = LocalSandboxRunner().run(request)

    assert result.ok is True
    assert result.stdout.strip() == "ok"


def test_local_sandbox_runner_timeout(tmp_path):
    request = SandboxRunRequest(
        command=[sys.executable, "-c", "import time; time.sleep(1)"],
        cwd=tmp_path,
        timeout_seconds=0,
    )

    result = LocalSandboxRunner().run(request)

    assert result.error_code == "sandbox.timeout"

