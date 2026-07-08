from xcode_agent.agent.semantic_compact import (
    build_semantic_message_summary,
    build_semantic_turn_summary,
)
from xcode_agent.llm.messages import LLMMessage


def test_semantic_message_summary_uses_stable_sections_and_preserves_facts():
    messages = [
        LLMMessage(role="user", content="请修复 pytest 失败，必须保留 DeepSeek 真实模型路径。"),
        LLMMessage(
            role="assistant",
            content="我会先阅读 src/xcode_agent/agent/history.py，然后更新 compact 逻辑。",
        ),
        LLMMessage(
            role="tool",
            content=(
                "run.pytest returned error\n"
                "error_code: run.pytest.failed\n"
                "FAILED tests/test_history.py::test_compact - AssertionError"
            ),
        ),
        LLMMessage(
            role="assistant",
            content="已完成修改 src/xcode_agent/agent/history.py，并验证测试通过。",
        ),
    ]

    summary = build_semantic_message_summary(messages, max_tokens=1_200)

    assert "## Task Goal" in summary
    assert "修复 pytest 失败" in summary
    assert "## User Constraints" in summary
    assert "必须保留 DeepSeek 真实模型路径" in summary
    assert "## Files Read" in summary
    assert "src/xcode_agent/agent/history.py" in summary
    assert "## Tool Results Summary" in summary
    assert "FAILED tests/test_history.py::test_compact" in summary
    assert "## Next Action" in summary


def test_semantic_turn_summary_carries_previous_summary_forward():
    summary = build_semantic_turn_summary(
        [("继续下一批，先做结构化压缩", "已完成 tool_result_compressor.py 并通过测试。")],
        previous_summary="Earlier decision: fake 模型不作为生产默认。",
        max_tokens=800,
    )

    assert "Semantic compact summary" in summary
    assert "Previous compact summary" in summary
    assert "fake 模型不作为生产默认" in summary
    assert "tool_result_compressor.py" in summary


def test_semantic_summary_does_not_rescan_old_compact_as_new_task():
    previous = (
        "Semantic compact summary:\n\n"
        "## Task Goal\n- old goal\n\n"
        "## Decisions Made\n- old decision"
    )
    summary = build_semantic_message_summary(
        [
            LLMMessage(role="user", content=previous, metadata={"compacted": True}),
            LLMMessage(role="user", content="continue current task"),
            LLMMessage(role="assistant", content="I updated src/xcode_agent/agent/history.py."),
        ],
        previous_summary=previous,
        max_tokens=1_200,
    )

    task_goal = summary.split("## Task Goal", 1)[1].split("## User Constraints", 1)[0]

    assert "Semantic compact summary" not in task_goal
    assert task_goal.count("old goal") == 0
    assert summary.count("old decision") <= 1


def test_semantic_summary_does_not_treat_generic_problem_word_as_open_problem():
    user = "必须保留真实模型配置，先检查问题"
    assistant = "已完成修改 src/xcode_agent/agent/history.py 并通过测试。"

    summary = build_semantic_turn_summary([(user, assistant)], max_tokens=1_000)
    open_problems = summary.split("## Current Open Problems", 1)[1].split("## Next Action", 1)[0]

    assert "(none captured)" in open_problems
