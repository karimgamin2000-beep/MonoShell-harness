"""Tests for the OpenCode-style TUI and new interactive slash commands."""

from __future__ import annotations

import io
from pathlib import Path

from rich.console import Console

from monoshell_harness.cli import _handle_slash_command
from monoshell_harness.harness import HarnessConfig, MonoShellHarness
from monoshell_harness.providers.base import LLMProvider, Message, ProviderResponse
from monoshell_harness.tui import (
    DARK_THEME,
    LIGHT_THEME,
    build_commands_block,
    build_monoshell_logo,
    build_prompt_box,
    build_status_bar,
    render_welcome_screen,
)


class _DummyProvider(LLMProvider):
    name = "openai"
    model = "gpt-4.1"

    def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
        return ProviderResponse(content="ok", tool_calls=[])


def test_tui_welcome_screen_renders_monoshell_logo_and_status(tmp_path: Path) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=100)
    render_welcome_screen(
        console,
        workspace=tmp_path,
        model="gpt-4.1",
        provider="openai",
        mode="Build",
        theme=DARK_THEME,
    )
    out = buf.getvalue()
    assert "v0.1.0" in out
    assert "/help" in out
    assert "/theme" in out
    assert "gpt-4.1" in out
    assert str(tmp_path) in out


def test_tui_builders_work_for_both_themes(tmp_path: Path) -> None:
    for theme in (DARK_THEME, LIGHT_THEME):
        assert build_monoshell_logo(theme=theme) is not None
        assert build_commands_block(theme=theme) is not None
        assert build_prompt_box(theme=theme, mode="Plan", model="m", provider="p") is not None
        assert build_status_bar(workspace=tmp_path, theme=theme) is not None


def test_cli_new_and_theme_slash_commands(tmp_path: Path) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=100)
    harness = MonoShellHarness(
        provider=_DummyProvider(),
        config=HarnessConfig(workspace_root=tmp_path),
    )
    first_id = harness.session.session_id
    ui_state: dict[str, object] = {"theme": DARK_THEME, "mode": "Build"}

    assert _handle_slash_command("/theme light", harness, console, ui_state=ui_state) is True
    assert ui_state["theme"] == LIGHT_THEME

    assert _handle_slash_command("/new", harness, console, ui_state=ui_state) is True
    assert harness.session.session_id != first_id
    assert "Started new session" in buf.getvalue()
