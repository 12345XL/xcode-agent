import json

from xcode_agent.cli import main
from xcode_agent.workspace.workspace import Workspace


def test_doctor_json_outputs_machine_readable_diagnostics(tmp_path, capsys):
    Workspace.init(tmp_path)

    main(
        [
            "doctor",
            "--root",
            str(tmp_path),
            "--state",
            "--security",
            "--locks",
            "--usage",
            "--json",
        ]
    )
    output = json.loads(capsys.readouterr().out)

    assert output["status"] == "ok"
    assert {"state", "security", "locks", "usage"}.issubset(output["diagnostics"])
