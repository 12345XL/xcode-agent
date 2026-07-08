import json

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_doctor_security_reports_local_security_assumptions(tmp_path, capsys):
    Workspace.init(tmp_path)

    main(["doctor", "--root", str(tmp_path), "--security", "--json"])
    output = json.loads(capsys.readouterr().out)

    checks = output["diagnostics"]["security"]["checks"]
    assert output["diagnostics"]["security"]["status"] == "PASS"
    assert checks["secret_redaction"] is True
    assert checks["local_only_platform_api"] is True
    assert checks["model_check_requires_live_flag"] is True
