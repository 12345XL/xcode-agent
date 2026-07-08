from xcode_agent.cli import main


def test_version_subcommand_outputs_product_name(capsys):
    main(["version"])

    assert capsys.readouterr().out.strip() == "xcode-agent 0.1.0"


def test_version_flag_outputs_product_name(capsys):
    main(["--version"])

    assert capsys.readouterr().out.strip() == "xcode-agent 0.1.0"
