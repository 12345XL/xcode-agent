from xcode_agent.agent import AgentTask
from xcode_agent.context.assembler_v2 import ContextAssemblerV2
from xcode_agent.context.budget import ContextBudget
from xcode_agent.context.memory import ContextMemory


def test_context_memory_add_text_and_list_recent_order():
    memory = ContextMemory()
    first = memory.add_text(kind="observation", content="old pytest failure", source="test")
    second = memory.add_text(kind="observation", content="new pytest failure", source="test")

    assert memory.list_recent() == [second, first]


def test_context_memory_search_returns_keyword_matches():
    memory = ContextMemory()
    memory.add_text(kind="observation", content="ruff failed import order", source="ruff")
    memory.add_text(kind="observation", content="pytest failed assertion", source="pytest")

    matches = memory.search("pytest assertion")

    assert len(matches) == 1
    assert matches[0].source == "pytest"


def test_context_memory_to_context_items_returns_context_item_objects():
    memory = ContextMemory()
    item = memory.add_text(
        kind="observation",
        content="pytest failed assertion",
        source="pytest",
        relevance_hint="test failure",
    )

    context_items = memory.to_context_items()

    assert context_items[0].source == "memory:pytest"
    assert context_items[0].metadata["memory_id"] == item.memory_id
    assert "test failure" in context_items[0].reason


def test_context_assembler_v2_includes_memory_context(tmp_path):
    (tmp_path / "XCODE.md").write_text("Use patch flow.", encoding="utf-8")
    task = AgentTask.create("Fix pytest", workspace=tmp_path)
    memory = ContextMemory()
    memory.add_text(
        kind="observation",
        content="pytest failed in tests/test_app.py",
        source="pytest",
        relevance_hint="failure output",
    )

    bundle = ContextAssemblerV2().assemble(
        root=tmp_path,
        task=task,
        context_memory=memory,
    )

    assert "Memory: observation" in bundle.content
    assert "pytest failed in tests/test_app.py" in bundle.content


def test_context_memory_obeys_budget_compression(tmp_path):
    (tmp_path / "XCODE.md").write_text("Use patch flow.", encoding="utf-8")
    task = AgentTask.create("Fix pytest", workspace=tmp_path)
    memory = ContextMemory()
    memory.add_text(kind="observation", content="A" * 2000, source="large")

    bundle = ContextAssemblerV2(budget=ContextBudget(max_chars=500)).assemble(
        root=tmp_path,
        task=task,
        context_memory=memory,
    )

    assert bundle.budget_report.used_chars <= bundle.budget_report.max_chars + 15
    assert bundle.budget_report.truncated_items or bundle.budget_report.dropped_items
