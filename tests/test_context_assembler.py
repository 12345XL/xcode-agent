from xcode_agent.context.assembler import ContextAssembler


def test_context_assembler_loads_project_rules(tmp_path):
    (tmp_path / "XCODE.md").write_text("# Rule\nDo tests.", encoding="utf-8")
    bundle = ContextAssembler().assemble_for_workspace(tmp_path)
    assert "Do tests." in bundle.project_rules
    assert bundle.metadata["root"] == str(tmp_path.resolve())
