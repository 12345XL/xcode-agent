import json

from xcode_agent.cli import main


def test_phase_g_keeps_security_boundaries_and_avoids_phase_h_scope(tmp_path, capsys):
    main(["init", str(tmp_path)])
    capsys.readouterr()

    main(["doctor", "--root", str(tmp_path), "--security", "--json"])
    doctor = json.loads(capsys.readouterr().out)
    checks = doctor["diagnostics"]["security"]["checks"]

    assert checks["external_tools_use_session_runtime"] is True
    assert checks["trace_explorer_read_only"] is True
    assert checks["model_check_requires_live_flag"] is True
    assert "multi_agent" not in doctor["phase_b_capabilities"]
