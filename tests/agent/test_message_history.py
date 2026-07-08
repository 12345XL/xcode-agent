from xcode_agent.agent.history import MessageHistory


def test_message_history_records_roles_and_trims():
    history = MessageHistory("run_test", max_messages=3, max_message_chars=6)

    history.add_system("rules")
    history.add_user("task")
    history.add_assistant("123456789")
    history.add_tool("result")

    messages = history.to_llm_messages()
    assert [message.role for message in messages] == ["user", "assistant", "tool"]
    assert messages[1].content == "123456\n...[trimmed]"
    assert "tool: result" in history.summarize()


def test_message_history_microcompacts_old_tool_results_by_token_budget():
    history = MessageHistory(
        "run_long",
        max_messages=None,
        max_tokens=2_000,
        microcompact_at=0.1,
        keep_recent_messages=2,
    )
    history.add_system("rules")
    history.add_user("task")
    history.add_tool("x" * 4_000, tool_call_id="call_old")
    history.add_assistant("working")
    history.add_user("continue")

    messages = history.to_llm_messages()

    assert "old tool result compacted" in messages[2].content
    assert history.usage_report()["used_tokens"] <= 2_000


def test_message_history_old_history_compacts_into_semantic_summary():
    history = MessageHistory(
        "run_semantic",
        max_messages=None,
        max_tokens=800,
        microcompact_at=2.0,
        keep_recent_messages=2,
    )
    history.add_system("rules")
    history.add_user("请修复 pytest 失败，必须保留 DeepSeek 配置。" + " details" * 200)
    history.add_assistant("我会修改 src/xcode_agent/agent/history.py。" + " done" * 200)
    history.add_tool(
        "run.pytest returned error\nFAILED tests/test_history.py::test_compact - AssertionError"
        + " noise" * 200
    )
    history.add_user("继续")
    history.add_assistant("working")
    history.add_user("current request")

    messages = history.to_llm_messages()
    compacted = next(message for message in messages if message.metadata.get("compacted"))

    assert compacted.metadata["compact_kind"] == "semantic"
    assert "Semantic compact summary" in compacted.content
    assert "## Task Goal" in compacted.content
    assert "## User Constraints" in compacted.content
    assert "## Tool Results Summary" in compacted.content
    assert "FAILED tests/test_history.py::test_compact" in compacted.content


def test_message_history_compaction_respects_small_token_budget():
    history = MessageHistory(
        "run_small",
        max_messages=None,
        max_tokens=600,
        microcompact_at=2.0,
        keep_recent_messages=2,
    )
    history.add_system("rules")
    for index in range(8):
        history.add_user(
            f"user request {index} must keep file src/file_{index}.py " + "x " * 120
        )
        history.add_assistant(
            f"I updated src/file_{index}.py and tests/test_{index}.py " + "y " * 120
        )

    history.to_llm_messages()

    assert history.token_usage() <= 600


def test_message_history_compaction_trims_large_system_context_for_small_budget():
    history = MessageHistory(
        "run_small_system",
        max_messages=None,
        max_tokens=600,
        microcompact_at=2.0,
        keep_recent_messages=4,
    )
    history.add_system("system context " * 300)
    for index in range(20):
        history.add_user(f"user asks {index} " + "x " * 160)
        history.add_assistant(f"assistant answers {index} " + "y " * 160)

    history.to_llm_messages()

    assert history.token_usage() <= 600
