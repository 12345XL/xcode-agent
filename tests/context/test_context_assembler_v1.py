from xcode_agent.context.assembler import ContextAssembler


def test_context_assembler_v1_includes_phase_rules_and_commands(tmp_path):
    (tmp_path / "XCODE.md").write_text("Always use patch flow.", encoding="utf-8")
    (tmp_path / "README.md").write_text("Project readme.", encoding="utf-8")

    bundle = ContextAssembler().assemble_for_agent(
        root=tmp_path,
        task="Fix tests",
        commands=[{"name": "run.pytest", "description": "Run pytest"}],
    )

    assert "Phase C - Single Agent Runtime" in bundle.content
    assert "Always use patch flow." in bundle.content
    assert "run.pytest" in bundle.content
    assert "For explanations, identity questions, status questions" in bundle.content
    assert "finish directly without inspecting the workspace" in bundle.content
    assert "require user confirmation" in bundle.content
    assert bundle.warnings == []


def test_context_assembler_v1_falls_back_without_xcode_md(tmp_path):
    bundle = ContextAssembler().assemble_for_agent(root=tmp_path, task="Inspect")

    assert bundle.warnings
    assert "fallback project rules" in bundle.content
