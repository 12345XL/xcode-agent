from xcode_agent.context.budget import ContextBudget
from xcode_agent.context.tokens import estimate_text_tokens, truncate_text_to_tokens


def test_token_estimator_handles_english_and_chinese_without_character_ratio_shortcut():
    assert estimate_text_tokens("a" * 400) == 100
    assert estimate_text_tokens("上下文窗口") == 5


def test_model_budget_reserves_live_conversation_space():
    budget = ContextBudget.for_model(
        context_window_tokens=1_000_000,
        max_output_tokens=32_768,
    )

    assert budget.safe_input_tokens == 924_232
    assert budget.max_tokens == 508_327
    assert budget.max_file_tokens == 250_000
    assert estimate_text_tokens(truncate_text_to_tokens("中" * 100, 20)) <= 24
