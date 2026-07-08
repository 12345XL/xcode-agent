import json

from xcode_agent.recovery.recovery_manager import RecoveryManager

from .test_interrupted_run_status import _create_interrupted_run


def test_recovery_event_redacts_fake_secret(tmp_path):
    run_id = _create_interrupted_run(tmp_path)

    RecoveryManager(tmp_path)._write_event(
        "recovery.test",
        run_id,
        {"Authorization": "Bearer secret-token-value"},
    )

    events = (tmp_path / ".xcode" / "recovery" / "events.jsonl").read_text(encoding="utf-8")
    event = json.loads(events.splitlines()[0])
    assert "secret-token-value" not in events
    assert event["payload"]["Authorization"] == "[REDACTED]"
