import asyncio
from types import SimpleNamespace

from textual import events
from textual.widgets import ContentSwitcher, Footer, Input, RichLog, Static, TextArea
from textual.widgets._footer import FooterKey

import xcode_agent.tui as tui_module
from xcode_agent.config import ProductConfigLoader
from xcode_agent.interactive import InteractiveSession, main
from xcode_agent.trust import WorkspaceTrustStore
from xcode_agent.tui import (
    USER_MESSAGE_BG,
    ApiKeyScreen,
    CopyModeScreen,
    ModelSelectScreen,
    QuestionHistoryScreen,
    WorkspaceTrustScreen,
    XcodeTuiApp,
    _display_cell_len,
    _render_user_message_block,
    run_tui,
)


class MemoryCredentialStore:
    def __init__(self):
        self.values = {}

    def get_api_key(self, key_name):
        return self.values.get(key_name)

    def set_api_key(self, key_name, value):
        self.values[key_name] = value

    def delete_api_key(self, key_name):
        return self.values.pop(key_name, None) is not None


def test_tui_windows_clipboard_helper_uses_powershell_utf8(monkeypatch):
    calls = []

    class Completed:
        returncode = 0

    def fake_which(name):
        if name == "powershell.exe":
            return "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"
        return None

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return Completed()

    monkeypatch.setattr(tui_module.shutil, "which", fake_which)
    monkeypatch.setattr(tui_module.subprocess, "run", fake_run)

    assert tui_module._copy_text_to_windows_clipboard("中文 copy") is True
    command, kwargs = calls[0]
    assert command[0].endswith("powershell.exe")
    assert "Set-Clipboard" in command[-1]
    assert kwargs["input"] == b"\xe4\xb8\xad\xe6\x96\x87 copy"


def test_tui_copy_to_clipboard_avoids_double_clipboard_write(tmp_path, monkeypatch):
    async def exercise():
        app = build_app(tmp_path)
        system_copies = []
        terminal_writes = []

        monkeypatch.setattr(
            tui_module,
            "_copy_text_to_system_clipboard",
            lambda text: system_copies.append(text) or True,
        )

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            monkeypatch.setattr(app._driver, "write", terminal_writes.append)

            app.copy_to_clipboard("copy once")

            assert app._clipboard == "copy once"
            assert system_copies == ["copy once"]
            assert terminal_writes == []

    asyncio.run(exercise())


def build_app(tmp_path, *, trusted=True, profile_name="fake", credential_store=None):
    store = WorkspaceTrustStore(tmp_path / "config" / "trusted.json")
    if trusted:
        store.trust(tmp_path)
    loader = ProductConfigLoader(tmp_path)
    profile = loader.require_model_profile(profile_name)
    session = InteractiveSession(root=tmp_path, model_profile=profile_name)
    return XcodeTuiApp(
        session=session,
        loader=loader,
        profile=profile,
        trust_store=store,
        credential_store=credential_store or MemoryCredentialStore(),
    )


def test_tui_renders_compact_header_empty_state_and_session_commands(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.pause()
            identity = app.query_one("#identity", Static).render()
            assert "Xcode Agent V0.1.0 Created by SummerLight" in str(identity)
            assert "fake" in str(app.query_one("#model-info", Static).render())
            assert app.query_one("#conversation-shell", ContentSwitcher).current == "empty-state"
            assert app.query_one("#empty-state", Static).region.y <= 4
            assert app.query_one("#prompt", TextArea).region.bottom <= 20
            assert str(app.query_one("#prompt", TextArea).border_subtitle) == ""

            app._handle_command("/plan on")
            assert app.session.planned is True
            assert app.session.planning_mode == "linear"
            assert str(app.query_one("#mode", Static).render()) == "PLAN"
            app._handle_command("/plan dag")
            assert app.session.planning_mode == "dag"
            assert str(app.query_one("#mode", Static).render()) == "DAG"

    asyncio.run(exercise())


def test_tui_footer_keeps_clickable_shortcuts(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.pause()
            await pilot.pause()

            footer = app.query_one("#shortcut-bar", Footer)
            assert footer.show_command_palette is False

            actions = {key.action: key for key in app.query(FooterKey)}
            assert "toggle_plan" in actions
            assert "clear_chat" in actions
            assert "open_copy_mode" in actions
            assert "open_question_history" in actions
            assert "copy_selection" not in actions
            assert "scroll_history_page_up" not in actions
            assert "scroll_history_page_down" not in actions

            actions["toggle_plan"].on_mouse_down()
            await pilot.pause()
            assert app.session.planned is True
            assert app.session.planning_mode == "linear"

            app.transcript.append("Assistant: copyable text")
            actions["open_copy_mode"].on_mouse_down()
            await pilot.pause()
            assert isinstance(app.screen, CopyModeScreen)

    asyncio.run(exercise())


def test_tui_renders_user_prompt_as_highlighted_block():
    block = _render_user_message_block("你是谁", width=24)

    assert block.plain.startswith("› 你是谁")
    assert _display_cell_len(block.plain.splitlines()[0]) >= 24
    assert any(USER_MESSAGE_BG in str(span.style) for span in block.spans)


def test_tui_compact_command_summarizes_older_turns(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        for index in range(5):
            app.session.conversation.append(
                (
                    f"user request {index} " + "details " * 240,
                    f"assistant answer {index} " + "implementation notes " * 240,
                )
            )
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app._handle_command("/compact")
            await pilot.pause()

            assert len(app.session.conversation) == 2
            assert app.session.conversation_summary.startswith("Semantic compact summary")
            assert app.query_one("#conversation-shell", ContentSwitcher).current == "conversation"

    asyncio.run(exercise())


def test_tui_status_tracks_runtime_stage_and_step(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app._set_busy(True)
            assert "Preparing" in str(app.query_one("#status", Static).render())
            assert "Preparing runtime" in str(
                app.query_one("#activity-detail", Static).render()
            )
            feed = app.query_one("#activity-feed", Static)
            assert feed.has_class("hidden") is False
            assert "Preparing runtime" in str(feed.render())

            app._handle_runtime_event("agent.step.started", {"step_index": 2})
            status = str(app.query_one("#status", Static).render())
            assert "Step 2/8" in status
            assert "Thinking" in status

            app._handle_runtime_event("agent.llm.requested", {})
            status = str(app.query_one("#status", Static).render())
            assert "Step 2/8" in status
            assert "Calling model" in status

            app._handle_runtime_event(
                "agent.llm.requested",
                {
                    "prompt_estimate": {
                        "estimated_prompt_tokens": 5624,
                        "tool_schema_tokens": 762,
                        "prompt_budget_remaining_tokens": 918608,
                    }
                },
            )
            detail = str(app.query_one("#activity-detail", Static).render())
            assert "5,624 tokens" in detail
            assert "schemas 762" in detail

            app._handle_runtime_event("agent.tool.requested", {"command": "run.pytest"})
            status = str(app.query_one("#status", Static).render())
            assert "Step 2/8" in status
            assert "Running tool" in status
            assert "run.pytest" in str(app.query_one("#activity-detail", Static).render())
            feed_text = str(app.query_one("#activity-feed", Static).render())
            assert "Prompt prepared" in feed_text
            assert "5,624 tokens" in feed_text
            assert "Running tool: run.pytest" in feed_text
            assert len(app.activity_feed) == 3

            app._set_busy(False)
            assert "Ready" in str(app.query_one("#status", Static).render())
            assert not str(app.query_one("#activity-detail", Static).render())
            assert app.query_one("#activity-feed", Static).has_class("hidden") is True

    asyncio.run(exercise())


def test_tui_copy_command_copies_session_transcript(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        copied = []

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app.copy_to_clipboard = copied.append
            app._write_user_message("检查项目环境")
            app._write_system("Model switched to deepseek.")
            app._handle_command("/copy")
            await pilot.pause()

            assert copied
            assert "You\n检查项目环境" in copied[-1]
            assert "System\nModel switched to deepseek." in copied[-1]
            assert "Copied this session transcript" in app.transcript[-1]

    asyncio.run(exercise())


def test_tui_copy_command_prefers_selected_text(tmp_path, monkeypatch):
    async def exercise():
        app = build_app(tmp_path)
        copied = []

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app.copy_to_clipboard = copied.append
            app._append_transcript("You", "whole transcript")
            monkeypatch.setattr(app.screen, "get_selected_text", lambda: "selected text")

            app.action_copy_selection()

            assert copied == ["selected text"]
            assert "Copied selected text" in app.transcript[-1]

    asyncio.run(exercise())


def test_tui_copy_shortcut_prefers_selected_text(tmp_path, monkeypatch):
    async def exercise():
        app = build_app(tmp_path)
        copied = []

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app.copy_to_clipboard = copied.append
            app._append_transcript("You", "whole transcript")
            monkeypatch.setattr(app.screen, "get_selected_text", lambda: "selected text")

            app.action_copy_selection()
            await pilot.pause()

            assert copied == ["selected text"]
            assert "Copied selected text" in app.transcript[-1]
            assert not isinstance(app.screen, QuestionHistoryScreen)

    asyncio.run(exercise())


def test_tui_drag_selection_auto_copies_history_text(tmp_path, monkeypatch):
    async def exercise():
        app = build_app(tmp_path)
        copied = []

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app.copy_to_clipboard = copied.append
            app._write_user_message("copy this exact span")
            log = app.query_one("#conversation", RichLog)
            app.screen.selections = {log: object()}
            monkeypatch.setattr(app.screen, "get_selected_text", lambda: "selected span")

            app._copy_selected_history_text_after_mouse_up()
            app._copy_selected_history_text_after_mouse_up()

            assert copied == ["selected span"]
            assert "Copied selected text" in app.transcript[-1]

    asyncio.run(exercise())


def test_tui_history_selection_uses_conversation_widget_text(tmp_path, monkeypatch):
    async def exercise():
        app = build_app(tmp_path)
        copied = []

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app.copy_to_clipboard = copied.append
            app._write_user_message("copy once")
            log = app.query_one("#conversation", RichLog)
            app.screen.selections = {log: object()}
            monkeypatch.setattr(app.screen, "get_selected_text", lambda: "copy once copy once")
            monkeypatch.setattr(log, "get_selection", lambda selection: ("copy once", "\n"))

            app._copy_selected_history_text_after_mouse_up()

            assert copied == ["copy once"]

    asyncio.run(exercise())


def test_tui_copy_mode_opens_without_prompt_subtitle_text(tmp_path):
    async def exercise():
        app = build_app(tmp_path)

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app._append_transcript("You", "copy this message")

            app.action_open_copy_mode()
            await pilot.pause()

            assert isinstance(app.screen, CopyModeScreen)
            assert str(app.query_one("#prompt", TextArea).border_subtitle) == ""
            copy_text = "\n".join(
                strip.text for strip in app.screen.query_one("#copy-text", RichLog).lines
            )
            assert "You" in copy_text
            assert "copy this message" in copy_text

    asyncio.run(exercise())


def test_tui_copy_mode_toggles_terminal_mouse_tracking(tmp_path, monkeypatch):
    async def exercise():
        app = build_app(tmp_path)
        calls = []

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            monkeypatch.setattr(
                app._driver,
                "_disable_mouse_support",
                lambda: calls.append("disable"),
                raising=False,
            )
            monkeypatch.setattr(
                app._driver,
                "_enable_mouse_support",
                lambda: calls.append("enable"),
                raising=False,
            )
            app._append_transcript("You", "copy this message")

            app.action_open_copy_mode()
            await pilot.pause()
            assert isinstance(app.screen, CopyModeScreen)
            assert calls == ["disable"]

            await pilot.press("escape")
            await pilot.pause()

            assert calls == ["disable", "enable"]
            assert not isinstance(app.screen, CopyModeScreen)

    asyncio.run(exercise())


def test_tui_copy_mode_enter_copies_all_text_fallback(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        copied = []

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app.copy_to_clipboard = copied.append
            app._append_transcript("You", "first message")
            app._append_transcript("SummerLight", "answer message")

            app.action_open_copy_mode()
            await pilot.pause()
            assert isinstance(app.screen, CopyModeScreen)

            await pilot.press("enter")
            await pilot.pause()

            assert copied == ["You\nfirst message\n\nSummerLight\nanswer message"]
            assert "Copied copy-mode text to clipboard." in app.transcript[-1]
            assert not isinstance(app.screen, CopyModeScreen)

    asyncio.run(exercise())


def test_tui_question_history_shows_previous_user_questions(tmp_path):
    async def exercise():
        app = build_app(tmp_path)

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app._append_transcript("You", "first question")
            app._append_transcript("System", "not a question")
            app._append_transcript("You", "second question")

            app.action_open_question_history()
            await pilot.pause()

            assert isinstance(app.screen, QuestionHistoryScreen)
            question_text = "\n".join(
                strip.text for strip in app.screen.query_one("#questions-text", RichLog).lines
            )
            assert "1. first question" in question_text
            assert "2. second question" in question_text
            assert "not a question" not in question_text

    asyncio.run(exercise())


def test_tui_question_history_reports_empty_session(tmp_path):
    async def exercise():
        app = build_app(tmp_path)

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()

            app.action_open_question_history()
            await pilot.pause()

            assert not isinstance(app.screen, QuestionHistoryScreen)
            assert "No previous questions yet." in app.transcript[-1]

    asyncio.run(exercise())


def test_tui_result_keeps_latest_question_visible_near_bottom(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        result = SimpleNamespace(
            final_message="回答内容\n" * 20,
            metadata={},
            steps=[object(), object()],
            status="ok",
            run_id="run_visible_question",
        )

        async with app.run_test(size=(120, 28)) as pilot:
            await pilot.pause()
            app._task_finished("介绍一下你的本地文件搜索功能", result)
            await pilot.pause()

            log_text = "\n".join(
                strip.text for strip in app.query_one("#conversation", RichLog).lines
            )
            assert "Asked: 介绍一下你的本地文件搜索功能" in log_text

    asyncio.run(exercise())


def test_tui_history_scroll_actions_work_when_prompt_has_focus(tmp_path):
    async def exercise():
        app = build_app(tmp_path)

        async with app.run_test(size=(100, 18)) as pilot:
            await pilot.pause()
            app._show_conversation()
            log = app.query_one("#conversation", RichLog)
            for index in range(80):
                log.write(f"line {index}")
            await pilot.pause()
            log.scroll_end(animate=False, immediate=True, x_axis=False)
            await pilot.pause()
            bottom = log.scroll_y

            app.action_scroll_history_page_up()
            await pilot.pause()

            assert log.scroll_y < bottom

    asyncio.run(exercise())


def test_tui_collapses_multiline_paste_but_submits_original_text(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        pasted = "first line\nsecond line\nthird line"
        submitted = []

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            prompt = app.query_one("#prompt", TextArea)

            assert app._handle_prompt_paste(pasted) is True
            assert prompt.text == "[Pasted text #1 +3 lines]"
            assert "paste again to expand" in str(prompt.border_subtitle)

            app._execute_task = submitted.append
            app.submit_current_input()
            await pilot.pause()

            assert submitted == [pasted]
            assert "You\n[Pasted text #1 +3 lines]" in app._transcript_text()

    asyncio.run(exercise())


def test_tui_repeated_same_paste_expands_placeholder(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        pasted = "alpha\nbeta"

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            prompt = app.query_one("#prompt", TextArea)

            assert app._handle_prompt_paste(pasted) is True
            assert prompt.text == "[Pasted text #1 +2 lines]"
            assert app._handle_prompt_paste(pasted) is True
            assert prompt.text == pasted
            assert str(prompt.border_subtitle) == ""

    asyncio.run(exercise())


def test_tui_short_prompt_paste_inserts_once_and_stops_event(tmp_path):
    async def exercise():
        app = build_app(tmp_path)

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            prompt = app.query_one("#prompt", TextArea)
            paste_event = events.Paste("copy once")

            await prompt._on_paste(paste_event)

            assert prompt.text == "copy once"
            assert paste_event._stop_propagation is True

    asyncio.run(exercise())


def test_tui_backspace_deletes_paste_placeholder_as_one_block(tmp_path):
    async def exercise():
        app = build_app(tmp_path)
        pasted = "alpha\nbeta\ngamma"

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            prompt = app.query_one("#prompt", TextArea)

            assert app._handle_prompt_paste(pasted) is True
            assert prompt.text == "[Pasted text #1 +3 lines]"
            prompt.action_delete_left()

            assert prompt.text == ""
            assert app.pasted_blocks == {}
            assert str(prompt.border_subtitle) == ""

    asyncio.run(exercise())


def test_tui_backspace_still_deletes_normal_text_one_character(tmp_path):
    async def exercise():
        app = build_app(tmp_path)

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            prompt = app.query_one("#prompt", TextArea)
            prompt.load_text("abc")
            prompt.move_cursor((0, 3))

            prompt.action_delete_left()

            assert prompt.text == "ab"

    asyncio.run(exercise())


def test_api_key_banner_can_configure_current_session(tmp_path, monkeypatch):
    async def exercise():
        monkeypatch.setenv("OPENAI_API_KEY", "")
        credentials = MemoryCredentialStore()
        app = build_app(
            tmp_path,
            profile_name="default",
            credential_store=credentials,
        )
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            assert app.query_one("#api-banner").has_class("hidden") is False
            banner = str(app.query_one("#empty-state", Static).render())
            assert "____" in banner
            assert "|___/" in banner

            await pilot.click("#api-configure")
            await pilot.pause()
            assert isinstance(app.screen, ApiKeyScreen)
            app.screen.query_one("#api-value", Input).value = "session-test-key"
            await pilot.click("#api-save-secure")
            await pilot.pause()

            assert credentials.get_api_key("OPENAI_API_KEY") == "session-test-key"
            assert app.query_one("#api-banner").has_class("hidden") is True
            assert app.query_one("#conversation-shell", ContentSwitcher).current == "conversation"

            app._handle_command("/key forget")
            assert credentials.get_api_key("OPENAI_API_KEY") is None
            assert app.query_one("#api-banner").has_class("hidden") is False

    asyncio.run(exercise())


def test_tui_requests_workspace_trust_on_first_launch(tmp_path):
    async def exercise():
        app = build_app(tmp_path, trusted=False)
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            await pilot.pause()
            assert isinstance(app.screen, WorkspaceTrustScreen)
            app._workspace_trust_decided(True)
            await pilot.pause()
            assert app.trust_store.is_trusted(tmp_path)

    asyncio.run(exercise())


def test_model_selector_uses_arrow_navigation_and_enter(tmp_path):
    async def exercise():
        app = build_app(tmp_path, profile_name="fake")
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app._handle_command("/model")
            await pilot.pause()

            assert isinstance(app.screen, ModelSelectScreen)
            assert app.screen.current_name == "fake"
            await pilot.press("up", "enter")
            await pilot.pause()

            assert app.session.model_profile == "default"
            assert not isinstance(app.screen, ModelSelectScreen)

    asyncio.run(exercise())


def test_model_selector_hides_fake_profile_for_real_sessions(tmp_path, monkeypatch):
    async def exercise():
        monkeypatch.setenv("OPENAI_API_KEY", "")
        app = build_app(tmp_path, profile_name="default")
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            app._handle_command("/model")
            await pilot.pause()

            assert isinstance(app.screen, ModelSelectScreen)
            assert all(profile.provider != "fake" for profile in app.screen.profiles)

    asyncio.run(exercise())


def test_xcode_entry_uses_tui_by_default(tmp_path, monkeypatch):
    captured = {}

    def fake_run_tui(**kwargs):
        captured.update(kwargs)
        return 7

    monkeypatch.setattr("xcode_agent.tui.run_tui", fake_run_tui)

    assert main(["--root", str(tmp_path), "--model", "fake"]) == 7
    assert captured["root"] == str(tmp_path)
    assert captured["model_profile"] == "fake"


def test_tui_run_enables_mouse_for_scroll_and_in_app_copy(tmp_path, monkeypatch):
    captured = {}

    def fake_app_run(self, **kwargs):
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(XcodeTuiApp, "run", fake_app_run)

    assert run_tui(root=tmp_path, model_profile="fake") == 0
    assert captured["mouse"] is True
