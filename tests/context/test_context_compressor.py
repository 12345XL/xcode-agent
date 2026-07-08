from xcode_agent.context.assembler_v2 import ContextItem
from xcode_agent.context.budget import ContextBudget
from xcode_agent.context.compressor import ContextCompressor


def test_context_compressor_limits_large_content_and_reports_budget():
    sticky = ContextItem.create(
        source="project_rules",
        title="Rules",
        content="A" * 300,
        relevance_score=100,
        metadata={"sticky": True},
    )
    low = ContextItem.create(
        source="other",
        title="Other",
        content="B" * 300,
        relevance_score=1,
    )

    content, selected, report = ContextCompressor().compress(
        [sticky, low],
        budget=ContextBudget(max_chars=220),
    )

    assert len(content) <= 235
    assert selected[0].metadata["truncated"] is True
    assert sticky.item_id in report.truncated_items
    assert low.item_id in report.dropped_items
    assert report.used_chars == len(content)
