from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markdown import Markdown
from rich.rule import Rule
from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    ContentSwitcher,
    Footer,
    Input,
    Label,
    ListItem,
    ListView,
    RichLog,
    Static,
    TextArea,
)

from xcode_agent import __version__
from xcode_agent.config import ProductConfigLoader
from xcode_agent.external_tools.mcp_config import update_workspace_mcp_server_enabled
from xcode_agent.external_tools.mcp_lifecycle import MCPManager
from xcode_agent.interactive import InteractiveSession, RuntimeBuilder, _parse_planning_mode
from xcode_agent.llm import LLMError, SecretResolver
from xcode_agent.llm.credentials import (
    CredentialStore,
    CredentialStoreError,
    SystemCredentialStore,
)
from xcode_agent.llm.profiles import ModelProfile
from xcode_agent.platform.errors import PlatformError
from xcode_agent.trust import WorkspaceTrustStore

EventStreamFactory = Callable[..., Any]
EventCallback = Callable[[str, dict[str, Any]], None]

BACKGROUND = "#0D0F12"
PANEL = "#111418"
BORDER = "#2A2F36"
TEXT = "#E6E6E6"
MUTED = "#8B949E"
ACCENT = "#FF7A45"
WARNING = "#EAB308"
SUCCESS = "#22C55E"
ERROR = "#EF4444"
USER_MESSAGE_BG = "#2A2F36"
USER_MESSAGE_TEXT = "#F2F4F8"
USER_MESSAGE_MARKER = "#A8B0BA"
PROMPT_DEFAULT_SUBTITLE = ""
PROMPT_PASTE_SUBTITLE = " paste again to expand "
PASTE_COLLAPSE_MIN_LINES = 2
PASTE_COLLAPSE_MIN_CHARS = 1200
PASTE_PLACEHOLDER_RE = re.compile(r"\[Pasted text #(?P<id>\d+) \+(?P<lines>\d+) lines\]")

_CODE_AGENT_BANNER = r"""
  ____          _           _                    _        _            _     _              _
 / ___|___   __| | ___     / \   __ _  ___ _ __ | |_     / \   ___ ___(_)___| |_ __ _ _ __ | |_
| |   / _ \ / _` |/ _ \   / _ \ / _` |/ _ \ '_ \| __|   / _ \ / __/ __| / __| __/ _` | '_ \| __|
| |__| (_) | (_| |  __/  / ___ \ (_| |  __/ | | | |_   / ___ \\__ \__ \ \__ \ || (_| | | | | |_
 \____\___/ \__,_|\___| /_/   \_\__, |\___|_| |_|\__| /_/   \_\___/___/_|___/\__\__,_|_| |_|\__|
                                |___/
""".strip("\n")


def _render_code_agent_banner() -> str:
    return _CODE_AGENT_BANNER


def _copy_text_to_system_clipboard(text: str) -> bool:
    if not text:
        return False
    if os.name == "nt":
        return _copy_text_to_windows_clipboard(text)
    return False


def _copy_text_to_windows_clipboard(text: str) -> bool:
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if powershell is not None:
        command = (
            "[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false); "
            "Set-Clipboard -Value ([Console]::In.ReadToEnd())"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            completed = subprocess.run(
                [
                    powershell,
                    "-NoLogo",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    command,
                ],
                input=text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                creationflags=creationflags,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            completed = None
        if completed is not None and completed.returncode == 0:
            return True

    clip = shutil.which("clip.exe") or shutil.which("clip")
    if clip is None:
        return False
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            [clip],
            input=text,
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            creationflags=creationflags,
            check=False,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False
    return completed.returncode == 0


def _display_cell_len(text: str) -> int:
    width = 0
    for char in text:
        if unicodedata.east_asian_width(char) in {"F", "W"}:
            width += 2
        else:
            width += 1
    return width


def _render_user_message_block(text: str, *, width: int) -> Text:
    lines = text.strip("\n").splitlines() or [""]
    available_width = max(12, width)
    block = Text()
    background_style = f"bold {USER_MESSAGE_TEXT} on {USER_MESSAGE_BG}"
    marker_style = f"bold {USER_MESSAGE_MARKER} on {USER_MESSAGE_BG}"

    for index, line in enumerate(lines):
        if index:
            block.append("\n")
        prefix = "› " if index == 0 else "  "
        rendered = f"{prefix}{line}"
        padding = " " * max(0, available_width - _display_cell_len(rendered))
        if index == 0:
            block.append("›", style=marker_style)
            block.append(f" {line}{padding}", style=background_style)
        else:
            block.append(f"{prefix}{line}{padding}", style=background_style)
    return block


class TuiStatusEventStream:
    """EventStream proxy that lets the TUI react to runtime events immediately."""

    def __init__(self, delegate: Any, on_event: EventCallback) -> None:
        self.delegate = delegate
        self.on_event = on_event

    def emit(
        self,
        event_type: str,
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any:
        try:
            self.on_event(event_type, payload or {})
        except Exception:
            pass
        if self.delegate is None:
            return None
        return self.delegate.emit(event_type, payload, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.delegate, name)


class PromptInput(TextArea):
    """Multiline editor that submits on Enter and inserts a line with Ctrl+N."""

    def action_delete_left(self) -> None:
        if self._delete_paste_placeholder("left"):
            return
        super().action_delete_left()

    def action_delete_right(self) -> None:
        if self._delete_paste_placeholder("right"):
            return
        super().action_delete_right()

    async def _on_paste(self, event: events.Paste) -> None:
        app = self.app
        if isinstance(app, XcodeTuiApp) and app._handle_prompt_paste(event.text):
            event.stop()
            event.prevent_default()
            return
        await super()._on_paste(event)
        event.stop()
        event.prevent_default()

    async def _on_key(self, event: events.Key) -> None:
        app = self.app
        if isinstance(app, XcodeTuiApp):
            if event.key == "enter":
                app.submit_current_input()
                event.stop()
                event.prevent_default()
                return
            if event.key in {"ctrl+n", "shift+enter"}:
                self.insert("\n")
                event.stop()
                event.prevent_default()
                return
        await super()._on_key(event)

    def _delete_paste_placeholder(self, direction: str) -> bool:
        if self.read_only or not self.selection.is_empty:
            return False
        cursor_offset = self._location_to_offset(self.cursor_location)
        for match in PASTE_PLACEHOLDER_RE.finditer(self.text):
            if direction == "left":
                should_delete = match.start() < cursor_offset <= match.end()
            else:
                should_delete = match.start() <= cursor_offset < match.end()
            if not should_delete:
                continue

            start = self._offset_to_location(match.start())
            end = self._offset_to_location(match.end())
            self.delete(start, end, maintain_selection_offset=False)
            self.move_cursor(start)
            app = self.app
            if isinstance(app, XcodeTuiApp):
                app._discard_pasted_block(match.group("id"), self.text)
            return True
        return False

    def _location_to_offset(self, location: tuple[int, int]) -> int:
        row, column = location
        lines = self.text.split("\n")
        return sum(len(line) + 1 for line in lines[:row]) + column

    def _offset_to_location(self, offset: int) -> tuple[int, int]:
        before = self.text[:offset]
        row = before.count("\n")
        line_start = before.rfind("\n") + 1
        return row, offset - line_start


class WorkspaceTrustScreen(ModalScreen[bool]):
    CSS = """
    WorkspaceTrustScreen {
        align: center middle;
        background: rgba(0, 0, 0, 0.78);
    }

    #trust-dialog {
        width: 78;
        height: auto;
        padding: 1 2;
        border: round #2A2F36;
        background: #111418;
    }

    #trust-title {
        height: 2;
        color: #E6E6E6;
        text-style: bold;
    }

    #trust-path {
        height: auto;
        margin-bottom: 1;
        color: #E6E6E6;
    }

    #trust-warning {
        height: auto;
        color: #8B949E;
    }

    #trust-actions {
        height: 3;
        align-horizontal: right;
        margin-top: 1;
    }

    #trust-actions Button {
        margin-left: 1;
    }

    #trust-yes {
        background: #FF7A45;
        color: #0D0F12;
    }
    """

    BINDINGS = [Binding("escape", "decline", "Exit")]

    def __init__(self, workspace: Path) -> None:
        super().__init__()
        self.workspace = workspace

    def compose(self) -> ComposeResult:
        with Vertical(id="trust-dialog"):
            yield Label("Accessing workspace", id="trust-title")
            yield Static(str(self.workspace), id="trust-path")
            yield Static(
                "Safety check: Is this a project you created or one you trust?\n\n"
                "SummerLight can read, edit, and execute files in this folder.",
                id="trust-warning",
            )
            with Horizontal(id="trust-actions"):
                yield Button("No, exit", id="trust-no")
                yield Button("Yes, I trust this folder", id="trust-yes", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "trust-yes")

    def action_decline(self) -> None:
        self.dismiss(False)


@dataclass(frozen=True)
class ApiKeySubmission:
    value: str
    remember: bool


class ApiKeyScreen(ModalScreen[ApiKeySubmission | None]):
    CSS = """
    ApiKeyScreen {
        align: center middle;
        background: rgba(0, 0, 0, 0.78);
    }

    #api-dialog {
        width: 72;
        height: auto;
        padding: 1 2;
        border: round #2A2F36;
        background: #111418;
    }

    #api-title {
        height: 2;
        color: #E6E6E6;
        text-style: bold;
    }

    #api-description {
        height: auto;
        margin-bottom: 1;
        color: #8B949E;
    }

    #api-value {
        height: 3;
        border: round #2A2F36;
    }

    #api-value:focus {
        border: round #FF7A45;
    }

    #api-actions {
        height: 3;
        align-horizontal: right;
        margin-top: 1;
    }

    #api-actions Button {
        margin-left: 1;
    }

    #api-save-secure {
        background: #FF7A45;
        color: #0D0F12;
    }
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, variable: str) -> None:
        super().__init__()
        self.variable = variable

    def compose(self) -> ComposeResult:
        with Vertical(id="api-dialog"):
            yield Label("Configure API key", id="api-title")
            yield Static(
                f"Enter {self.variable}. Save it in Windows Credential Manager to reuse it "
                "across projects, or use it only for this session.",
                id="api-description",
            )
            yield Input(password=True, placeholder=self.variable, id="api-value")
            with Horizontal(id="api-actions"):
                yield Button("Cancel", id="api-cancel")
                yield Button("Use once", id="api-use-once")
                yield Button(
                    "Save securely",
                    id="api-save-secure",
                    variant="primary",
                )

    def on_mount(self) -> None:
        self.query_one("#api-value", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        value = event.value.strip()
        self.dismiss(ApiKeySubmission(value, remember=True) if value else None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "api-cancel":
            self.dismiss(None)
            return
        value = self.query_one("#api-value", Input).value.strip()
        if not value:
            return
        self.dismiss(
            ApiKeySubmission(
                value,
                remember=event.button.id == "api-save-secure",
            )
        )

    def action_cancel(self) -> None:
        self.dismiss(None)


class CopyModeScreen(ModalScreen[str | None]):
    CSS = """
    CopyModeScreen {
        layout: vertical;
        background: #0D0F12;
        color: #E6E6E6;
    }

    #copy-header {
        height: 4;
        min-height: 4;
        padding: 0 2;
        background: #111418;
        border-bottom: solid #2A2F36;
    }

    #copy-title {
        height: 2;
        color: #E6E6E6;
        text-style: bold;
    }

    #copy-help {
        height: 2;
        color: #8B949E;
    }

    #copy-text {
        height: 1fr;
        padding: 1 2;
        background: #0D0F12;
        scrollbar-color: #2A2F36;
        scrollbar-background: #111418;
    }

    #copy-footer {
        height: 1;
        padding: 0 2;
        background: #111418;
        color: #8B949E;
    }
    """

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("enter", "copy_all", "Copy all", priority=True),
        Binding("pageup", "scroll_page_up", "Page up", show=False),
        Binding("pagedown", "scroll_page_down", "Page down", show=False),
        Binding("up", "scroll_up", "Up", show=False),
        Binding("down", "scroll_down", "Down", show=False),
        Binding("home", "scroll_home", "Top", show=False),
        Binding("end", "scroll_end", "Bottom", show=False),
    ]

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text
        self._disabled_mouse_tracking = False

    def compose(self) -> ComposeResult:
        with Vertical(id="copy-header"):
            yield Label("Copy message", id="copy-title")
            yield Static(
                "Mouse tracking is off here: drag-select text like a normal terminal, "
                "then use your terminal copy shortcut. Esc returns.",
                id="copy-help",
            )
        yield RichLog(id="copy-text", wrap=True, auto_scroll=False)
        yield Static(
            "PgUp/PgDn/Home/End scroll   Enter copies all text",
            id="copy-footer",
        )

    def on_mount(self) -> None:
        self._disabled_mouse_tracking = self._set_terminal_mouse_tracking(False)
        log = self.query_one("#copy-text", RichLog)
        log.write(Text(self.text))
        log.focus()
        self.call_after_refresh(log.scroll_end, animate=False, x_axis=False)

    def on_unmount(self) -> None:
        if self._disabled_mouse_tracking:
            self._set_terminal_mouse_tracking(True)

    def action_copy_all(self) -> None:
        self.dismiss(self.text)

    def action_scroll_page_up(self) -> None:
        self._scroll_text("page_up")

    def action_scroll_page_down(self) -> None:
        self._scroll_text("page_down")

    def action_scroll_up(self) -> None:
        self._scroll_text("up")

    def action_scroll_down(self) -> None:
        self._scroll_text("down")

    def action_scroll_home(self) -> None:
        self._scroll_text("home")

    def action_scroll_end(self) -> None:
        self._scroll_text("end")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _scroll_text(self, direction: str) -> None:
        log = self.query_one("#copy-text", RichLog)
        if direction == "page_up":
            log.scroll_page_up(animate=False)
        elif direction == "page_down":
            log.scroll_page_down(animate=False)
        elif direction == "up":
            log.scroll_up(animate=False)
        elif direction == "down":
            log.scroll_down(animate=False)
        elif direction == "home":
            log.scroll_home(animate=False, x_axis=False)
        elif direction == "end":
            log.scroll_end(animate=False, x_axis=False)

    def _set_terminal_mouse_tracking(self, enabled: bool) -> bool:
        driver = getattr(self.app, "_driver", None)
        method_name = "_enable_mouse_support" if enabled else "_disable_mouse_support"
        method = getattr(driver, method_name, None)
        if not callable(method):
            return False
        try:
            method()
        except Exception:
            return False
        return True


class QuestionHistoryScreen(ModalScreen[None]):
    CSS = """
    QuestionHistoryScreen {
        layout: vertical;
        background: #0D0F12;
        color: #E6E6E6;
    }

    #questions-header {
        height: 4;
        min-height: 4;
        padding: 0 2;
        background: #111418;
        border-bottom: solid #2A2F36;
    }

    #questions-title {
        height: 2;
        color: #E6E6E6;
        text-style: bold;
    }

    #questions-help {
        height: 2;
        color: #8B949E;
    }

    #questions-text {
        height: 1fr;
        padding: 1 2;
        background: #0D0F12;
        scrollbar-color: #2A2F36;
        scrollbar-background: #111418;
    }

    #questions-footer {
        height: 1;
        padding: 0 2;
        background: #111418;
        color: #8B949E;
    }
    """

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Close", priority=True),
        Binding("pageup", "scroll_page_up", "Page up", show=False),
        Binding("pagedown", "scroll_page_down", "Page down", show=False),
        Binding("up", "scroll_up", "Up", show=False),
        Binding("down", "scroll_down", "Down", show=False),
        Binding("home", "scroll_home", "Top", show=False),
        Binding("end", "scroll_end", "Bottom", show=False),
    ]

    def __init__(self, questions: list[str]) -> None:
        super().__init__()
        self.questions = questions

    def compose(self) -> ComposeResult:
        with Vertical(id="questions-header"):
            yield Label("Previous questions", id="questions-title")
            yield Static(
                "All user prompts from this TUI session.",
                id="questions-help",
            )
        yield RichLog(id="questions-text", wrap=True, auto_scroll=False)
        yield Static(
            "PgUp/PgDn/Home/End scroll   Esc or Q close",
            id="questions-footer",
        )

    def on_mount(self) -> None:
        log = self.query_one("#questions-text", RichLog)
        for index, question in enumerate(self.questions, start=1):
            if index > 1:
                log.write(Text("─" * 24, style=BORDER))
            log.write(
                Text.assemble(
                    (f"{index}. ", f"bold {ACCENT}"),
                    (question, TEXT),
                )
            )
        log.focus()

    def action_scroll_page_up(self) -> None:
        self._scroll_text("page_up")

    def action_scroll_page_down(self) -> None:
        self._scroll_text("page_down")

    def action_scroll_up(self) -> None:
        self._scroll_text("up")

    def action_scroll_down(self) -> None:
        self._scroll_text("down")

    def action_scroll_home(self) -> None:
        self._scroll_text("home")

    def action_scroll_end(self) -> None:
        self._scroll_text("end")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _scroll_text(self, direction: str) -> None:
        log = self.query_one("#questions-text", RichLog)
        if direction == "page_up":
            log.scroll_page_up(animate=False)
        elif direction == "page_down":
            log.scroll_page_down(animate=False)
        elif direction == "up":
            log.scroll_up(animate=False)
        elif direction == "down":
            log.scroll_down(animate=False)
        elif direction == "home":
            log.scroll_home(animate=False, x_axis=False)
        elif direction == "end":
            log.scroll_end(animate=False, x_axis=False)


class ModelSelectScreen(ModalScreen[str | None]):
    CSS = """
    ModelSelectScreen {
        align: center middle;
        background: rgba(0, 0, 0, 0.78);
    }

    #model-dialog {
        width: 88;
        height: auto;
        max-height: 22;
        padding: 1 2;
        border: round #2A2F36;
        background: #111418;
    }

    #model-title {
        height: 2;
        color: #E6E6E6;
        text-style: bold;
    }

    #model-help {
        height: 2;
        color: #8B949E;
    }

    #model-list {
        height: auto;
        max-height: 14;
        background: #111418;
    }

    #model-list > ListItem {
        height: 2;
        padding: 0 1;
        color: #8B949E;
    }

    #model-list:focus > ListItem.-highlight {
        color: #E6E6E6;
        background: #2A2F36;
        border-left: thick #FF7A45;
    }
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, profiles: list[ModelProfile], current_name: str) -> None:
        super().__init__()
        self.profiles = profiles
        self.current_name = current_name

    def compose(self) -> ComposeResult:
        current_index = next(
            (
                index
                for index, profile in enumerate(self.profiles)
                if profile.name == self.current_name
            ),
            0,
        )
        items = [
            ListItem(Label(self._profile_label(profile)))
            for profile in self.profiles
        ]
        with Vertical(id="model-dialog"):
            yield Label("Select model", id="model-title")
            yield Static("↑/↓ move   Enter select   Esc cancel", id="model-help")
            yield ListView(*items, initial_index=current_index, id="model-list")

    def on_mount(self) -> None:
        self.query_one("#model-list", ListView).focus()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        self.dismiss(self.profiles[event.index].name)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _profile_label(self, profile: ModelProfile) -> Text:
        current = profile.name == self.current_name
        return Text.assemble(
            ("✓ " if current else "  ", SUCCESS if current else MUTED),
            (profile.name, f"bold {TEXT}" if current else TEXT),
            (f"   {profile.model}", MUTED),
            (f"   {profile.provider}", "dim"),
        )


class XcodeTuiApp(App[int]):
    """Claude-inspired terminal UI backed by the existing Xcode Agent runtime."""

    ENABLE_COMMAND_PALETTE = False

    CSS = """
    Screen {
        layout: vertical;
        background: #0D0F12;
        color: #E6E6E6;
    }

    #header {
        height: 3;
        min-height: 3;
        padding: 0 2;
        background: #111418;
        border-bottom: solid #2A2F36;
    }

    #identity {
        width: 44;
        content-align: center middle;
    }

    #model-info {
        width: 25;
        color: #E6E6E6;
        content-align: center middle;
    }

    #workspace-info {
        width: 1fr;
        color: #8B949E;
        content-align: right middle;
    }

    #api-banner {
        height: 3;
        min-height: 3;
        margin: 1 2 0 2;
        padding: 0 1;
        background: #111418;
        border-left: thick #EAB308;
    }

    #api-banner.hidden {
        display: none;
    }

    #api-message {
        width: 1fr;
        height: 3;
        color: #EAB308;
        content-align: left middle;
    }

    #api-banner Button {
        width: auto;
        min-width: 10;
        height: 3;
        min-height: 3;
        margin-left: 1;
        color: #8B949E;
        background: #111418;
        border: none;
    }

    #api-configure {
        color: #E6E6E6;
        text-style: bold;
    }

    #conversation-shell {
        height: 1fr;
        min-height: 3;
        margin: 0 2;
        background: #0D0F12;
    }

    #conversation {
        height: 1fr;
        padding: 0 1;
        background: #0D0F12;
        scrollbar-color: #2A2F36;
        scrollbar-background: #111418;
    }

    #empty-state {
        height: 1fr;
        min-height: 3;
        padding: 1 1;
        color: #8B949E;
        background: #0D0F12;
        content-align: center middle;
    }

    #status-row {
        height: 1;
        margin: 0 3;
        color: #8B949E;
    }

    #activity-detail {
        height: 1;
        margin: 0 3;
        color: #8B949E;
    }

    #activity-feed {
        height: 3;
        margin: 0 3;
        padding: 0 1;
        color: #8B949E;
        background: #0D0F12;
    }

    #activity-feed.hidden {
        display: none;
    }

    #status {
        width: 1fr;
    }

    #mode {
        width: auto;
        color: #8B949E;
        text-style: bold;
    }

    #mode.plan {
        color: #FF7A45;
    }

    #prompt {
        height: 4;
        min-height: 4;
        max-height: 8;
        margin: 0 2;
        border: round #2A2F36;
        background: #111418;
        color: #E6E6E6;
    }

    #prompt:focus {
        border: round #FF7A45;
    }

    #shortcut-bar {
        height: 2;
        padding: 0 2;
        border-top: solid #2A2F36;
        background: #111418;
        color: #8B949E;
        scrollbar-size: 0 0;
    }

    #shortcut-bar FooterKey {
        width: auto;
        height: 1;
        margin: 0 1 0 0;
        background: #111418;
    }

    #shortcut-bar FooterKey .footer-key--key {
        color: #FF7A45;
        background: #111418;
        text-style: bold;
        padding: 0 1;
    }

    #shortcut-bar FooterKey .footer-key--description {
        color: #E6E6E6;
        background: #111418;
        padding: 0 1 0 0;
    }

    #shortcut-bar FooterKey:hover {
        background: #1A1F25;
    }

    #shortcut-bar FooterKey:hover .footer-key--key {
        background: #1A1F25;
    }

    #shortcut-bar FooterKey:hover .footer-key--description {
        background: #1A1F25;
    }

    XcodeTuiApp.compact #workspace-info {
        display: none;
    }

    XcodeTuiApp.compact #model-info {
        width: 1fr;
    }

    """

    BINDINGS = [
        Binding("ctrl+p", "toggle_plan", "Plan", priority=True),
        Binding("ctrl+l", "clear_chat", "Clear", priority=True),
        Binding("ctrl+shift+c", "copy_selection", "Copy selection", priority=True, show=False),
        Binding("ctrl+o", "open_copy_mode", "Copy", priority=True),
        Binding("ctrl+r", "open_question_history", "Questions", priority=True),
        Binding(
            "pageup",
            "scroll_history_page_up",
            "History up",
            key_display="PgUp",
            priority=True,
            show=False,
        ),
        Binding(
            "pagedown",
            "scroll_history_page_down",
            "History down",
            key_display="PgDn",
            priority=True,
            show=False,
        ),
        Binding("home", "scroll_history_home", "Top", priority=True, show=False),
        Binding("end", "scroll_history_end", "Bottom", priority=True, show=False),
        Binding("ctrl+q", "quit_app", "Quit", priority=True),
    ]

    def __init__(
        self,
        *,
        session: InteractiveSession,
        loader: ProductConfigLoader,
        profile: ModelProfile,
        trust_store: WorkspaceTrustStore,
        credential_store: CredentialStore | None = None,
        runtime_builder: RuntimeBuilder | None = None,
        event_stream_factory: EventStreamFactory | None = None,
    ) -> None:
        super().__init__()
        self.session = session
        self.loader = loader
        self.profile = profile
        self.trust_store = trust_store
        self.credential_store = credential_store or SystemCredentialStore()
        self.runtime_builder = runtime_builder
        self.event_stream_factory = event_stream_factory
        self.mcp_manager = MCPManager(
            self.session.root,
            self.loader.load_platform_config(),
            persistent=True,
        )
        self.busy = False
        self.api_banner_dismissed = False
        self.session_api_keys: set[str] = set()
        self.activity_phase = "Ready"
        self.activity_detail = ""
        self.activity_recent = ""
        self.activity_feed: list[str] = []
        self.activity_step: int | None = None
        self.transcript: list[str] = []
        self.pasted_blocks: dict[str, str] = {}
        self.next_paste_id = 1
        self.last_collapsed_paste_text = ""
        self.last_collapsed_paste_placeholder = ""
        self.last_auto_copied_selection = ""
        self.title = "Xcode Agent"
        self.sub_title = "SummerLight"

    def compose(self) -> ComposeResult:
        with Horizontal(id="header"):
            yield Static(self._header_identity(), id="identity")
            yield Static(self.profile.model, id="model-info")
            yield Static(str(self.session.root), id="workspace-info")
        with Horizontal(
            id="api-banner",
            classes=None if self._api_key_missing() else "hidden",
        ):
            yield Static(self._api_banner_text(), id="api-message")
            yield Button("Configure", id="api-configure", compact=True, flat=True)
            yield Button("Dismiss", id="api-dismiss", compact=True, flat=True)
        with ContentSwitcher(initial="empty-state", id="conversation-shell"):
            yield Static(
                "Code Agent Assistant",
                id="empty-state",
            )
            yield RichLog(id="conversation", markup=True, wrap=True, auto_scroll=True)
        yield Static(self._activity_feed_text(False), id="activity-feed", classes="hidden")
        yield Static(self._activity_detail_text(False), id="activity-detail")
        with Horizontal(id="status-row"):
            yield Static(self._status_text(False), id="status")
            yield Static(
                self._mode_label(),
                id="mode",
                classes="plan" if self.session.planned else None,
            )
        yield PromptInput(id="prompt", placeholder="Ask SummerLight to work on this project...")
        yield Footer(id="shortcut-bar", show_command_palette=False)

    def on_mount(self) -> None:
        prompt = self.query_one("#prompt", PromptInput)
        prompt.border_title = " Message "
        self._reset_prompt_subtitle()
        self._update_responsive_classes()
        if self.mcp_manager.config.enabled and self.mcp_manager.config.autostart:
            self.mcp_manager.start()
        if self.trust_store.is_trusted(self.session.root):
            prompt.focus()
        else:
            self.call_after_refresh(self._request_workspace_trust)

    def on_unmount(self) -> None:
        self.mcp_manager.stop()

    def copy_to_clipboard(self, text: str) -> None:
        self._clipboard = text
        if _copy_text_to_system_clipboard(text):
            return
        super().copy_to_clipboard(text)

    def on_resize(self, event: events.Resize) -> None:
        self._update_responsive_classes(event.size.width, event.size.height)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        self.call_after_refresh(self._copy_selected_history_text_after_mouse_up)

    def _update_responsive_classes(
        self,
        width: int | None = None,
        height: int | None = None,
    ) -> None:
        width = width or self.size.width
        self.set_class(width < 92, "compact")
        self._refresh_empty_state(width)

    def _request_workspace_trust(self) -> None:
        self.push_screen(WorkspaceTrustScreen(self.session.root), self._workspace_trust_decided)

    def _workspace_trust_decided(self, trusted: bool | None) -> None:
        if not trusted:
            self.exit(1)
            return
        try:
            self.trust_store.trust(self.session.root)
        except OSError as exc:
            self._write_error(f"Could not save workspace trust: {exc}")
            self.exit(2)
            return
        self.query_one("#prompt", PromptInput).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "api-configure":
            self._open_api_key_screen()
        elif event.button.id == "api-dismiss":
            self.api_banner_dismissed = True
            self._refresh_api_banner()

    def _open_api_key_screen(self) -> None:
        variable = self.profile.api_key_env or "API key"
        self.push_screen(ApiKeyScreen(variable), self._api_key_configured)

    def _api_key_configured(self, submission: ApiKeySubmission | None) -> None:
        if submission is None:
            self.query_one("#prompt", PromptInput).focus()
            return
        variable = self.profile.api_key_env
        if variable is None:
            self._write_error("This model profile does not define an API key variable.")
            return
        if submission.remember:
            try:
                self.credential_store.set_api_key(variable, submission.value)
            except (CredentialStoreError, ValueError) as exc:
                self._write_error(f"Could not save the API key securely: {exc}")
                self.query_one("#prompt", PromptInput).focus()
                return
        os.environ[variable] = submission.value
        self.session_api_keys.add(variable)
        self.api_banner_dismissed = False
        self._refresh_api_banner()
        if submission.remember:
            self._write_system(
                f"{variable} saved in the system credential manager for future sessions."
            )
        else:
            self._write_system(f"{variable} configured for this session only.")
        self.query_one("#prompt", PromptInput).focus()

    def _handle_prompt_paste(self, text: str) -> bool:
        if not self._should_collapse_paste(text):
            self._reset_prompt_subtitle()
            return False

        prompt = self.query_one("#prompt", PromptInput)
        if (
            text == self.last_collapsed_paste_text
            and self.last_collapsed_paste_placeholder
            and self.last_collapsed_paste_placeholder in prompt.text
        ):
            prompt.load_text(
                prompt.text.replace(self.last_collapsed_paste_placeholder, text, 1)
            )
            self.last_collapsed_paste_text = ""
            self.last_collapsed_paste_placeholder = ""
            self._reset_prompt_subtitle()
            return True

        paste_id = str(self.next_paste_id)
        self.next_paste_id += 1
        line_count = max(1, len(text.splitlines()))
        placeholder = f"[Pasted text #{paste_id} +{line_count} lines]"
        self.pasted_blocks[paste_id] = text
        self.last_collapsed_paste_text = text
        self.last_collapsed_paste_placeholder = placeholder
        prompt.insert(placeholder)
        prompt.border_subtitle = PROMPT_PASTE_SUBTITLE
        return True

    def _should_collapse_paste(self, text: str) -> bool:
        if not text:
            return False
        line_count = max(1, len(text.splitlines()))
        return (
            line_count >= PASTE_COLLAPSE_MIN_LINES
            or len(text) >= PASTE_COLLAPSE_MIN_CHARS
        )

    def _expand_pasted_placeholders(self, text: str) -> str:
        def replace(match: re.Match[str]) -> str:
            paste_id = match.group("id")
            return self.pasted_blocks.get(paste_id, match.group(0))

        return PASTE_PLACEHOLDER_RE.sub(replace, text)

    def _discard_pasted_block(self, paste_id: str, prompt_text: str) -> None:
        self.pasted_blocks.pop(paste_id, None)
        if self.last_collapsed_paste_placeholder not in prompt_text:
            self.last_collapsed_paste_text = ""
            self.last_collapsed_paste_placeholder = ""
        if not PASTE_PLACEHOLDER_RE.search(prompt_text):
            self._reset_prompt_subtitle()

    def _reset_prompt_subtitle(self) -> None:
        self.query_one("#prompt", PromptInput).border_subtitle = PROMPT_DEFAULT_SUBTITLE

    def submit_current_input(self) -> None:
        prompt = self.query_one("#prompt", PromptInput)
        display_text = prompt.text.strip()
        if not display_text or self.busy:
            return
        prompt.load_text("")
        self._reset_prompt_subtitle()
        if display_text.startswith("/"):
            self._handle_command(display_text)
            return
        task_text = self._expand_pasted_placeholders(display_text).strip()
        if not task_text:
            return
        self._write_user_message(display_text)
        self._set_busy(True)
        self._execute_task(task_text)

    def _handle_command(self, line: str) -> None:
        command, _, argument = line.partition(" ")
        command = command.lower()
        argument = argument.strip()
        if command in {"/exit", "/quit"}:
            self.exit(0)
        elif command == "/help":
            self._write_markdown(
                "**Commands**\n\n"
                "- `/context` — show context-window usage\n"
                "- `/compact` — summarize older conversation turns\n"
                "- `/model [list|NAME]` — inspect or switch model\n"
                "- `/key [configure|status|forget]` — manage the current model key\n"
                "- `/mcp [status|tools|check|enable|disable]` — manage MCP tools\n"
                "- `/plan [off|linear|dag|on]` — set planning mode\n"
                "- `/status` — show session status\n"
                "- `/copy` — copy selected text, or this session transcript\n"
                "- Drag-select message text to copy it automatically\n"
                "- `Ctrl+O` - open copy view\n"
                "- `Ctrl+Shift+C` — copy selected TUI text\n"
                "- `Ctrl+R` — show previous questions from this session\n"
                "- Mouse wheel scrolls history; Shift+drag is the terminal fallback\n"
                "- `/clear` — clear this conversation\n"
                "- `/exit` — leave Xcode Agent"
            )
        elif command == "/clear":
            self.action_clear_chat()
        elif command == "/status":
            last_run = "none"
            if self.session.last_result is not None:
                result = self.session.last_result
                last_run = f"{result.run_id} ({result.status}, {len(result.steps)} steps)"
            self._write_markdown(
                f"**Workspace:** `{self.session.root}`  \n"
                f"**Model:** `{self.session.model_profile}`  \n"
                f"**Planning:** `{self.session.planning_mode}`  \n"
                f"**Last run:** `{last_run}`  \n"
                f"**MCP:** `{self._mcp_status_summary()}`"
            )
        elif command == "/context":
            report = self.session.context_report()
            details = self._context_detail_lines(report)
            self._write_markdown(
                "**Context usage**\n\n"
                f"- Conversation: `{report['conversation_tokens']:,}` / "
                f"`{report['conversation_budget_tokens']:,}` tokens "
                f"(`{report['conversation_percentage']}%`)\n"
                f"- Usable model input: `{report['usable_input_tokens']:,}` tokens\n"
                f"- Max output reserved: `{report['max_output_tokens']:,}` tokens\n"
                f"- Reasoning reserved: `{report['reasoning_reserve_tokens']:,}` tokens\n"
                f"- Summary reserved: `{report['summary_reserve_tokens']:,}` tokens\n"
                f"- Compact buffer: `{report['compact_buffer_tokens']:,}` tokens\n"
                f"- Provider margin: `{report['provider_error_margin_tokens']:,}` tokens\n"
                f"- Model window: `{report['context_window_tokens']:,}` tokens"
                + details
            )
        elif command == "/compact":
            report = self.session.compact_conversation()
            if report.changed:
                self._write_markdown(
                    "**Conversation compacted**\n\n"
                    f"- Tokens: `{report.before_tokens:,}` → `{report.after_tokens:,}`\n"
                    f"- Compacted turns: `{report.compacted_turns}`\n"
                    f"- Kept recent turns: `{report.kept_turns}`\n"
                    f"- Summary: `{report.summary_tokens:,}` tokens"
                )
            else:
                self._write_system(f"Nothing to compact: {report.reason}")
        elif command == "/plan":
            self._set_plan(argument)
        elif command == "/model":
            self._handle_model(argument)
        elif command == "/key":
            self._handle_key(argument)
        elif command == "/mcp":
            self._handle_mcp(argument)
        elif command == "/copy":
            self.action_copy_selection()
        else:
            self._write_error(f"Unknown command: {command}. Type /help for commands.")

    def _context_detail_lines(self, report: dict[str, Any]) -> str:
        lines: list[str] = []
        context_report = report.get("last_context_budget_report") or {}
        if context_report:
            used = context_report.get("used_tokens")
            max_tokens = context_report.get("max_tokens")
            if used is not None and max_tokens is not None:
                lines.append(f"- Last project context: `{used:,}` / `{max_tokens:,}` tokens")

        llm_report = report.get("last_llm_usage_report") or {}
        if not llm_report:
            lines.append("- Last LLM request: `none`")
            return "\n" + "\n".join(lines)

        prompt = llm_report.get("prompt_estimate") or {}
        role_tokens = prompt.get("role_tokens") or {}
        estimated = llm_report.get("estimated_prompt_tokens")
        actual = llm_report.get("actual_prompt_tokens")
        ratio = llm_report.get("estimate_ratio")
        remaining = prompt.get("prompt_budget_remaining_tokens")
        lines.append(
            "- Last prompt: "
            f"`{int(estimated or 0):,}` estimated"
            + (f", `{int(actual):,}` actual" if actual is not None else "")
            + (f", ratio `{ratio}`" if ratio is not None else "")
            + (f", `{int(remaining):,}` remaining" if remaining is not None else "")
        )
        lines.append(
            "- Prompt parts: "
            f"system `{int(role_tokens.get('system') or 0):,}`, "
            f"user `{int(role_tokens.get('user') or 0):,}`, "
            f"assistant `{int(role_tokens.get('assistant') or 0):,}`, "
            f"tool `{int(role_tokens.get('tool') or 0):,}`, "
            f"schemas `{int(prompt.get('tool_schema_tokens') or 0):,}`"
        )
        return "\n" + "\n".join(lines)

    def _set_plan(self, argument: str) -> None:
        mode = _parse_planning_mode(argument)
        if mode is not None:
            self.session.set_planning_mode(mode)
        elif argument:
            self._write_error("Usage: /plan [off|linear|dag|on]")
            return
        self._refresh_mode()
        self._write_system(f"Planning is {self.session.planning_mode}.")

    def _handle_model(self, argument: str) -> None:
        if not argument or argument.lower() == "list":
            profiles = [
                profile
                for profile in self.loader.list_model_profiles()
                if profile.provider != "fake"
                or profile.name == self.session.model_profile
            ]
            self.push_screen(
                ModelSelectScreen(profiles, self.session.model_profile),
                self._model_selected,
            )
            return
        try:
            profile = self.loader.require_model_profile(argument)
        except PlatformError as exc:
            self._write_error(str(exc))
            return
        self._apply_model(profile)

    def _model_selected(self, profile_name: str | None) -> None:
        if profile_name is None:
            self.query_one("#prompt", PromptInput).focus()
            return
        try:
            profile = self.loader.require_model_profile(profile_name)
        except PlatformError as exc:
            self._write_error(str(exc))
            return
        self._apply_model(profile)

    def _apply_model(self, profile: ModelProfile) -> None:
        self.profile = profile
        self.session.configure_model(profile)
        self.api_banner_dismissed = False
        self.query_one("#model-info", Static).update(profile.model)
        self._refresh_api_banner()
        self._write_system(f"Model switched to {profile.name} ({profile.model}).")

    def _handle_key(self, argument: str) -> None:
        variable = self.profile.api_key_env
        if variable is None:
            self._write_error("The current model does not use an API key.")
            return
        action = argument.lower() or "status"
        if action == "configure":
            self._open_api_key_screen()
            return
        if action == "status":
            environment_value = os.environ.get(variable)
            try:
                saved = self.credential_store.get_api_key(variable) is not None
            except CredentialStoreError as exc:
                self._write_error(str(exc))
                return
            if environment_value:
                source = "environment"
            else:
                source = "credential manager" if saved else "missing"
            self._write_system(f"{variable}: {source}.")
            return
        if action == "forget":
            try:
                removed = self.credential_store.delete_api_key(variable)
            except CredentialStoreError as exc:
                self._write_error(str(exc))
                return
            if variable in self.session_api_keys:
                os.environ.pop(variable, None)
                self.session_api_keys.discard(variable)
            self.api_banner_dismissed = False
            self._refresh_api_banner()
            message = "Removed the saved API key." if removed else "No saved API key was found."
            self._write_system(f"{variable}: {message}")
            return
        self._write_error("Usage: /key [configure|status|forget]")

    def _handle_mcp(self, argument: str) -> None:
        action, _, value = argument.partition(" ")
        action = action.strip().lower() or "status"
        value = value.strip()
        if action == "status":
            self._write_markdown("**MCP status**\n\n" + self._format_mcp_status())
            return
        if action == "tools":
            self.mcp_manager.start()
            tools = [tool.to_dict() for tool in self.mcp_manager.tool_definitions(value or None)]
            if not tools:
                self._write_system("No MCP tools discovered.")
                return
            lines = [f"- `{tool['command_name']}` — {tool['description']}" for tool in tools]
            self._write_markdown("**MCP tools**\n\n" + "\n".join(lines))
            return
        if action == "check":
            result = self.mcp_manager.check(value or None)
            body = json.dumps(result, ensure_ascii=False, indent=2)
            self._write_markdown("**MCP check**\n\n" + f"```json\n{body}\n```")
            return
        if action in {"enable", "disable"}:
            if not value:
                self._write_error(f"Usage: /mcp {action} SERVER")
                return
            try:
                update_workspace_mcp_server_enabled(
                    self.loader.workspace_config_path,
                    value,
                    enabled=action == "enable",
                )
                self.mcp_manager.stop()
                self.mcp_manager = MCPManager(
                    self.session.root,
                    self.loader.load_platform_config(),
                    persistent=True,
                )
                if action == "enable":
                    self.mcp_manager.connect_server(value)
                state = "enabled" if action == "enable" else "disabled"
                self._write_system(f"MCP server {value} {state}.")
            except PlatformError as exc:
                self._write_error(str(exc))
            return
        self._write_error("Usage: /mcp [status|tools|check|enable SERVER|disable SERVER]")

    def _format_mcp_status(self) -> str:
        status = self.mcp_manager.status()
        lines = [
            f"- Enabled: `{status['enabled']}`",
            f"- Autostart: `{status['autostart']}`",
            f"- Tools: `{status['tool_count']}`",
        ]
        for server in status["servers"]:
            lines.append(
                f"- `{server['name']}` enabled=`{server['enabled']}` "
                f"connected=`{server['connected']}` tools=`{server['tool_count']}` "
                f"error=`{server['last_error'] or ''}`"
            )
        return "\n".join(lines)

    def _mcp_status_summary(self) -> str:
        status = self.mcp_manager.status()
        server_count = len(status["servers"])
        connected = sum(1 for server in status["servers"] if server["connected"])
        errors = sum(1 for server in status["servers"] if server["last_error"])
        return (
            f"{connected}/{server_count} connected, "
            f"{status['tool_count']} tools, {errors} errors"
        )

    @work(thread=True, exclusive=True, group="agent-run")
    def _execute_task(self, task: str) -> None:
        try:
            runtime_builder = self.runtime_builder
            if runtime_builder is None:
                from xcode_agent.cli import build_agent_runtime

                runtime_builder = build_agent_runtime
            event_stream_factory = self.event_stream_factory
            if event_stream_factory is None:
                from xcode_agent.cli import project_event_stream

                event_stream_factory = project_event_stream
            event_stream = event_stream_factory(self.session.root, ensure_layout=True)
            runtime = runtime_builder(
                root=self.session.root,
                event_stream=TuiStatusEventStream(
                    event_stream,
                    lambda event_type, payload: self.call_from_thread(
                        self._handle_runtime_event,
                        event_type,
                        payload,
                    ),
                ),
                model_profile=self.session.model_profile,
                max_steps=self.session.max_steps,
                mcp_manager=self.mcp_manager,
            )
            prompt = self.session.prompt_with_context(task)
            if self.session.planning_mode == "dag":
                result = runtime.run_planned_dag(
                    prompt,
                    workspace=self.session.root,
                    cwd=self.session.root,
                )
            elif self.session.planning_mode == "linear":
                result = runtime.run_planned(
                    prompt,
                    workspace=self.session.root,
                    cwd=self.session.root,
                )
            else:
                result = runtime.run(
                    prompt,
                    workspace=self.session.root,
                    cwd=self.session.root,
                )
        except (LLMError, PlatformError, OSError, ValueError) as exc:
            error_code = getattr(exc, "error_code", type(exc).__name__)
            self.call_from_thread(self._task_failed, f"[{error_code}] {exc}")
            return
        except Exception as exc:  # Keep unexpected runtime failures inside the TUI.
            self.call_from_thread(self._task_failed, f"[{type(exc).__name__}] {exc}")
            return
        self.call_from_thread(self._task_finished, task, result)

    def _task_finished(self, task: str, result: Any) -> None:
        self.session.last_result = result
        self.session.last_context_budget_report = result.metadata.get("context_budget_report")
        self.session.last_llm_usage_report = result.metadata.get("llm_usage_report")
        answer = result.final_message.strip() or "(No final message.)"
        self.session.remember(task, answer)
        self._show_conversation()
        log = self.query_one("#conversation", RichLog)
        log.write(Text("SummerLight", style=f"bold {ACCENT}"))
        log.write(Markdown(answer))
        run_line = f"{result.status} · run {result.run_id} · {len(result.steps)} steps"
        log.write(
            Text(
                run_line,
                style=MUTED,
            )
        )
        log.write(
            Text.assemble(
                ("Asked: ", MUTED),
                (self._short_user_question(task), USER_MESSAGE_MARKER),
            )
        )
        log.write(Rule(style=BORDER))
        self._append_transcript("SummerLight", f"{answer}\n{run_line}")
        self._set_busy(False)

    def _task_failed(self, message: str) -> None:
        self._write_error(message)
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        if busy:
            self.activity_phase = "Preparing"
            self.activity_detail = ""
            self.activity_recent = "Preparing runtime and workspace context."
            self.activity_feed = []
            self._record_activity(self.activity_recent)
            self.activity_step = None
        else:
            self.activity_phase = "Ready"
            self.activity_detail = ""
            self.activity_recent = ""
            self.activity_feed = []
            self.activity_step = None
        prompt = self.query_one("#prompt", PromptInput)
        prompt.read_only = busy
        self._refresh_activity_status()
        if not busy:
            prompt.focus()

    def _handle_runtime_event(self, event_type: str, payload: dict[str, Any]) -> None:
        phase, detail, step_index = self._activity_from_runtime_event(event_type, payload)
        if phase is None:
            return
        self.activity_phase = phase
        self.activity_detail = detail
        recent = self._activity_detail_from_runtime_event(event_type, payload)
        if recent:
            self.activity_recent = recent
            self._record_activity(recent)
        if step_index is not None:
            self.activity_step = step_index
        if self.busy:
            self._refresh_activity_status()

    def _activity_from_runtime_event(
        self,
        event_type: str,
        payload: dict[str, Any],
    ) -> tuple[str | None, str, int | None]:
        step_index = self._event_step_index(payload)
        command = str(payload.get("command") or payload.get("tool") or "")
        if event_type in {"agent.context.assembled", "context.v2.compressed"}:
            return "Reading context", "", step_index
        if event_type == "agent.step.started":
            return "Thinking", "", step_index
        if event_type == "agent.llm.requested":
            if payload.get("finalization"):
                return "Summarizing result", "", step_index
            return "Calling model", "", step_index
        if event_type == "agent.llm.responded":
            return "Parsing response", "", step_index
        if event_type == "agent.action.parsed":
            action_type = str(payload.get("type") or "")
            if action_type == "finish":
                return "Finishing", "", step_index
            if action_type == "call_tool":
                return "Preparing tool", "", step_index
            return "Planning action", action_type, step_index
        if event_type in {"agent.tool.requested", "tool.started"}:
            return "Running tool", command, step_index
        if event_type in {"agent.tool.observed", "tool.finished"}:
            return "Tool finished", command, step_index
        if event_type == "agent.step.completed":
            return "Checkpointing", "", step_index
        if event_type == "agent.run.completed":
            return "Finalizing", "", step_index
        if event_type in {"agent.llm.failed", "agent.run.failed", "tool.failed"}:
            return "Failed", command, step_index
        return None, "", step_index

    def _activity_detail_from_runtime_event(
        self,
        event_type: str,
        payload: dict[str, Any],
    ) -> str:
        command = str(payload.get("command") or payload.get("tool") or "")
        if event_type == "agent.context.assembled":
            context_chars = payload.get("context_chars")
            if context_chars is not None:
                return f"Project context assembled: {int(context_chars):,} chars."
            return "Project context assembled."
        if event_type == "context.v2.compressed":
            budget = payload.get("budget_report") or {}
            used = budget.get("used_tokens")
            limit = budget.get("max_tokens")
            if used is not None and limit is not None:
                return f"Project context compressed: {int(used):,} / {int(limit):,} tokens."
            return "Project context compressed."
        if event_type == "context.v2.selected":
            selected = payload.get("selected_item_ids") or []
            if isinstance(selected, list):
                return f"Selected {len(selected)} context item(s)."
            return "Selected project context."
        if event_type == "agent.step.started":
            step_index = self._event_step_index(payload)
            if step_index is not None:
                return f"Starting agent step {step_index}/{self.session.max_steps}."
            return "Starting agent step."
        if event_type == "agent.llm.requested":
            prompt = payload.get("prompt_estimate") or {}
            estimated = prompt.get("estimated_prompt_tokens")
            schemas = prompt.get("tool_schema_tokens")
            remaining = prompt.get("prompt_budget_remaining_tokens")
            label = "Final prompt" if payload.get("finalization") else "Prompt"
            parts = []
            if estimated is not None:
                parts.append(f"{int(estimated):,} tokens")
            if schemas:
                parts.append(f"schemas {int(schemas):,}")
            if remaining is not None:
                parts.append(f"{int(remaining):,} remaining")
            return f"{label}: " + " · ".join(parts) if parts else f"{label} prepared."
        if event_type == "agent.llm.responded":
            tool_calls = int(payload.get("tool_call_count") or 0)
            content_chars = int(payload.get("content_chars") or 0)
            if tool_calls:
                return f"Model responded with {tool_calls} tool call(s), {content_chars:,} chars."
            return f"Model responded with {content_chars:,} chars."
        if event_type == "agent.action.parsed":
            action_type = str(payload.get("type") or "action")
            return f"Parsed action: {action_type}."
        if event_type in {"agent.tool.requested", "tool.started"}:
            return f"Running tool: {command}." if command else "Running tool."
        if event_type in {"agent.tool.observed", "tool.finished"}:
            ok = payload.get("ok")
            status = "ok" if ok is True else "error" if ok is False else "done"
            error_code = payload.get("error_code")
            if command and error_code:
                return f"Tool finished: {command} · {status} · {error_code}."
            if command:
                return f"Tool finished: {command} · {status}."
            return f"Tool finished: {status}."
        if event_type == "agent.step.completed":
            step_index = self._event_step_index(payload)
            tool_ok = payload.get("tool_ok")
            suffix = "tool ok" if tool_ok is True else "tool error" if tool_ok is False else "done"
            if step_index is not None:
                return f"Step {step_index}/{self.session.max_steps} completed · {suffix}."
            return f"Step completed · {suffix}."
        if event_type == "agent.run.completed":
            step_count = payload.get("step_count")
            if step_count is not None:
                return f"Run completed in {int(step_count)} step(s)."
            return "Run completed."
        if event_type in {"agent.llm.failed", "agent.run.failed", "tool.failed"}:
            error_code = payload.get("error_code") or payload.get("reason") or "unknown error"
            return f"Failed: {error_code}."
        return ""

    def _event_step_index(self, payload: dict[str, Any]) -> int | None:
        for key in ("step_index", "agent_step_index"):
            value = payload.get(key)
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
        return None

    def _refresh_activity_status(self) -> None:
        self.query_one("#status", Static).update(self._status_text(self.busy))
        feed = self.query_one("#activity-feed", Static)
        feed.update(self._activity_feed_text(self.busy))
        feed.set_class(not self.busy or not self.activity_feed, "hidden")
        self.query_one("#activity-detail", Static).update(
            self._activity_detail_text(self.busy)
        )

    def _record_activity(self, message: str) -> None:
        message = message.strip()
        if not message:
            return
        if self.activity_feed and self.activity_feed[-1] == message:
            return
        self.activity_feed.append(message)
        self.activity_feed = self.activity_feed[-3:]

    def _write_user_message(self, text: str) -> None:
        self._show_conversation()
        log = self.query_one("#conversation", RichLog)
        width = log.size.width or max(12, self.size.width - 6)
        log.write(_render_user_message_block(text, width=width))
        self._append_transcript("You", text)

    def _write_markdown(self, text: str) -> None:
        self._show_conversation()
        self.query_one("#conversation", RichLog).write(Markdown(text))
        self._append_transcript("System", text)

    def _write_system(self, text: str) -> None:
        self._show_conversation()
        self.query_one("#conversation", RichLog).write(Text(text, style=MUTED))
        self._append_transcript("System", text)

    def _write_error(self, text: str) -> None:
        self._show_conversation()
        self.query_one("#conversation", RichLog).write(Text(f"⚠ {text}", style=ERROR))
        self._append_transcript("Error", text)

    def _append_transcript(self, speaker: str, text: str) -> None:
        content = text.strip()
        if not content:
            return
        self.transcript.append(f"{speaker}\n{content}")

    def _transcript_text(self) -> str:
        return "\n\n".join(self.transcript).strip()

    def _question_history(self) -> list[str]:
        questions: list[str] = []
        for item in self.transcript:
            speaker, _, content = item.partition("\n")
            if speaker == "You" and content.strip():
                questions.append(content.strip())
        return questions

    def _show_conversation(self) -> None:
        self.query_one("#conversation-shell", ContentSwitcher).current = "conversation"

    def _header_identity(self) -> Text:
        return Text.assemble(
            ("Xcode Agent ", f"bold {TEXT}"),
            (f"V{__version__} Created by ", MUTED),
            ("SummerLight", f"bold {ACCENT}"),
        )

    def _refresh_empty_state(self, width: int | None = None) -> None:
        empty_state = self.query_one("#empty-state", Static)
        available_width = (width or self.size.width) - 6
        banner = _render_code_agent_banner()
        banner_width = max(len(line) for line in banner.splitlines())
        if available_width >= banner_width:
            content = Text(banner, style="#5C6570", justify="center")
        else:
            content = Text(
                "C O D E   A G E N T   A S S I S T A N T",
                style=f"bold {MUTED}",
                justify="center",
            )
        empty_state.update(content)

    def _api_key_missing(self) -> bool:
        return (
            self.profile.provider != "fake"
            and SecretResolver(credential_store=self.credential_store).resolve_api_key(
                self.profile
            )
            is None
        )

    def _api_banner_text(self) -> Text:
        variable = self.profile.api_key_env or "API key"
        return Text.assemble(
            ("⚠ API key missing  ", f"bold {WARNING}"),
            (f"Set {variable} before sending a task.", MUTED),
        )

    def _refresh_api_banner(self) -> None:
        missing = self._api_key_missing()
        banner = self.query_one("#api-banner", Horizontal)
        banner.set_class(not missing or self.api_banner_dismissed, "hidden")
        self.query_one("#api-message", Static).update(self._api_banner_text())

    def _status_text(self, busy: bool) -> Text:
        if busy:
            parts: list[str] = []
            if self.activity_step is not None:
                parts.append(f"Step {self.activity_step}/{self.session.max_steps}")
            parts.append(self.activity_phase or "Working")
            return Text.assemble(("◐ ", ACCENT), (" · ".join(parts), MUTED))
        return Text.assemble(("● ", SUCCESS), ("Ready", MUTED))

    def _activity_detail_text(self, busy: bool) -> Text:
        if not busy or not self.activity_recent:
            return Text("")
        return Text.assemble(
            ("↳ ", BORDER),
            (self._short_status_detail(self.activity_recent), MUTED),
        )

    def _activity_feed_text(self, busy: bool) -> Text:
        if not busy or not self.activity_feed:
            return Text("")
        feed = Text()
        for index, item in enumerate(self.activity_feed[-3:]):
            if index:
                feed.append("\n")
            feed.append("• ", style=BORDER)
            feed.append(self._short_status_detail(item), style=MUTED)
        return feed

    def _short_status_detail(self, detail: str) -> str:
        detail = detail.strip()
        if len(detail) <= 96:
            return detail
        return detail[:93].rstrip() + "..."

    def _short_user_question(self, text: str) -> str:
        question = " ".join(text.strip().split())
        if len(question) <= 120:
            return question
        return question[:117].rstrip() + "..."

    def _mode_label(self) -> str:
        if self.session.planning_mode == "dag":
            return "DAG"
        return "PLAN" if self.session.planning_mode == "linear" else "ACT"

    def action_scroll_history_page_up(self) -> None:
        self._scroll_history("page_up")

    def action_scroll_history_page_down(self) -> None:
        self._scroll_history("page_down")

    def action_scroll_history_home(self) -> None:
        self._scroll_history("home")

    def action_scroll_history_end(self) -> None:
        self._scroll_history("end")

    def _scroll_history(self, direction: str) -> None:
        if self.query_one("#conversation-shell", ContentSwitcher).current != "conversation":
            return
        log = self.query_one("#conversation", RichLog)
        if direction in {"page_up", "home"}:
            log.auto_scroll = False
        if direction == "page_up":
            log.scroll_page_up(animate=False)
        elif direction == "page_down":
            log.scroll_page_down(animate=False)
        elif direction == "home":
            log.scroll_home(animate=False, x_axis=False)
        elif direction == "end":
            log.scroll_end(animate=False, x_axis=False)
            log.auto_scroll = True

    def action_toggle_plan(self) -> None:
        next_mode = {
            "off": "linear",
            "linear": "dag",
            "dag": "off",
        }[self.session.planning_mode]
        self.session.set_planning_mode(next_mode)
        self._refresh_mode()
        self._write_system(f"Planning is {self.session.planning_mode}.")

    def _refresh_mode(self) -> None:
        mode = self.query_one("#mode", Static)
        mode.update(self._mode_label())
        mode.set_class(self.session.planned, "plan")

    def action_clear_chat(self) -> None:
        self.session.conversation.clear()
        self.session.conversation_summary = ""
        self.session.last_result = None
        self.session.last_context_budget_report = None
        self.session.last_llm_usage_report = None
        self.transcript.clear()
        self.pasted_blocks.clear()
        self.last_collapsed_paste_text = ""
        self.last_collapsed_paste_placeholder = ""
        self.last_auto_copied_selection = ""
        self._reset_prompt_subtitle()
        self.query_one("#conversation", RichLog).clear()
        self.query_one("#conversation-shell", ContentSwitcher).current = "empty-state"

    def _copy_selected_history_text_after_mouse_up(self) -> None:
        selected = self._selected_history_text()
        if not selected:
            self.last_auto_copied_selection = ""
            return
        if selected == self.last_auto_copied_selection:
            return
        self.last_auto_copied_selection = selected
        self.copy_to_clipboard(selected)
        self._write_system("Copied selected text to clipboard.")

    def _selected_history_text(self) -> str:
        if not self._selection_touches_conversation():
            return ""
        return self._selected_conversation_text() or self._selected_text()

    def _selection_touches_conversation(self) -> bool:
        try:
            log = self.query_one("#conversation", RichLog)
        except Exception:
            return False
        selections = getattr(self.screen, "selections", None) or {}
        for widget in selections:
            if widget is log or getattr(widget, "id", None) == "conversation":
                return True
        return False

    def action_open_question_history(self) -> None:
        questions = self._question_history()
        if not questions:
            self._write_system("No previous questions yet.")
            return
        self.push_screen(QuestionHistoryScreen(questions), self._question_history_closed)

    def _question_history_closed(self, _: None) -> None:
        self.query_one("#prompt", PromptInput).focus()

    def action_open_copy_mode(self) -> None:
        transcript = self._transcript_text()
        if not transcript:
            self._write_system("Nothing to copy yet.")
            return
        self.push_screen(CopyModeScreen(transcript), self._copy_mode_finished)

    def _copy_mode_finished(self, text: str | None) -> None:
        if text:
            self.copy_to_clipboard(text)
            self._write_system("Copied copy-mode text to clipboard.")
        self.query_one("#prompt", PromptInput).focus()

    def action_copy_selection(self) -> None:
        selected = self._selected_text()
        if selected:
            self.copy_to_clipboard(selected)
            self._write_system("Copied selected text to clipboard.")
            return
        transcript = self._transcript_text()
        if transcript:
            self.copy_to_clipboard(transcript)
            self._write_system("Copied this session transcript to clipboard.")
            return
        self._write_system("Nothing to copy yet.")

    def _selected_text(self) -> str:
        if self._selection_touches_conversation():
            selected = self._selected_conversation_text()
            if selected:
                return selected
        selected = self._selected_text_from(self.screen)
        if selected:
            return selected
        try:
            log = self.query_one("#conversation", RichLog)
        except Exception:
            return ""
        return self._selected_text_from(log)

    def _selected_conversation_text(self) -> str:
        try:
            log = self.query_one("#conversation", RichLog)
        except Exception:
            return ""
        selections = getattr(self.screen, "selections", None) or {}
        selected_parts: list[str] = []
        for widget, selection in selections.items():
            if widget is not log and getattr(widget, "id", None) != "conversation":
                continue
            get_selection = getattr(widget, "get_selection", None)
            if not callable(get_selection):
                continue
            try:
                selected = get_selection(selection)
            except Exception:
                continue
            if selected is None:
                continue
            if isinstance(selected, tuple | list):
                selected_parts.extend(str(part) for part in selected)
            else:
                selected_parts.append(str(selected))
        return "".join(selected_parts).rstrip("\n")

    def _selected_text_from(self, source: object) -> str:
        get_selected_text = getattr(source, "get_selected_text", None)
        if not callable(get_selected_text):
            return ""
        try:
            selected = get_selected_text()
        except Exception:
            return ""
        if selected is None:
            return ""
        return str(selected).strip("\n")

    def action_quit_app(self) -> None:
        if not self.busy:
            self.exit(0)


def run_tui(
    *,
    root: str | Path = ".",
    model_profile: str | None = None,
    planned: bool = False,
    max_steps: int = 8,
    trust_store: WorkspaceTrustStore | None = None,
    credential_store: CredentialStore | None = None,
    runtime_builder: RuntimeBuilder | None = None,
    event_stream_factory: EventStreamFactory | None = None,
) -> int:
    workspace = Path(root).expanduser().resolve()
    console = Console(stderr=True)
    if not workspace.is_dir():
        console.print(f"[bold red]Workspace does not exist or is not a directory:[/] {workspace}")
        return 2
    if max_steps < 1:
        console.print("[bold red]--max-steps must be at least 1.[/]")
        return 2

    loader = ProductConfigLoader(workspace)
    selected = model_profile or loader.load_platform_config().model_profile or "default"
    try:
        profile = loader.require_model_profile(selected)
    except PlatformError as exc:
        console.print(f"[bold red]{exc}[/]")
        console.print("Use `xcode-agent model --root . list` to see available profiles.")
        return 2

    session = InteractiveSession(
        root=workspace,
        model_profile=profile.name,
        planned=planned,
        max_steps=max_steps,
        context_window_tokens=profile.context_window_tokens,
        max_output_tokens=profile.max_output_tokens,
        reasoning_reserve_tokens=profile.reasoning_reserve_tokens,
        summary_reserve_tokens=profile.summary_reserve_tokens,
        compact_buffer_tokens=profile.compact_buffer_tokens,
        provider_error_margin_tokens=profile.provider_error_margin_tokens,
    )
    app = XcodeTuiApp(
        session=session,
        loader=loader,
        profile=profile,
        trust_store=trust_store or WorkspaceTrustStore(),
        credential_store=credential_store,
        runtime_builder=runtime_builder,
        event_stream_factory=event_stream_factory,
    )
    # Let Textual receive mouse events so the conversation pane can use wheel scrolling
    # and in-app selection. Ctrl+O opens a copy view with mouse tracking disabled;
    # most terminals still expose native selection with Shift+drag as an escape hatch.
    return int(app.run(mouse=True) or 0)
