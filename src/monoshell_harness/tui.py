"""OpenCode-inspired terminal UI components for MonoShell-harness."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rich.align import Align
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import __version__

# 3-row uniform geometric block letters for MONO + SHELL (same baseline)
_LOGO_MONO: tuple[str, ...] = (
    "█▄ ▄█  ▄▀▀▄  █▄  █  ▄▀▀▄  ",
    "█ ▀ █  █  █  █ ▀▄█  █  █  ",
    "█   █  ▀▄▄▀  █   █  ▀▄▄▀  ",
)

_LOGO_SHELL: tuple[str, ...] = (
    "▄▀▀▀  █  █  █▀▀▀  █     █   ",
    "▀▀▀▄  █▀▀█  █▀▀   █     █   ",
    "▄▄▄▀  █  █  █▄▄▄  █▄▄▄  █▄▄▄",
)


@dataclass(frozen=True)
class TuiTheme:
    name: str
    mono_color: str
    shell_color: str
    accent: str
    muted: str
    box_bg: str
    text_color: str


DARK_THEME = TuiTheme(
    name="dark",
    mono_color="bright_black",
    shell_color="bold bright_white",
    accent="bold #60a5fa",
    muted="dim white",
    box_bg="on #161822",
    text_color="white",
)

LIGHT_THEME = TuiTheme(
    name="light",
    mono_color="grey50",
    shell_color="bold black",
    accent="bold blue",
    muted="dim black",
    box_bg="on grey93",
    text_color="black",
)

THEMES: dict[str, TuiTheme] = {
    "dark": DARK_THEME,
    "light": LIGHT_THEME,
}

QUICK_COMMANDS: tuple[tuple[str, str], ...] = (
    ("/help", "show help"),
    ("/sessions", "list or switch sessions"),
    ("/new", "start a new session"),
    ("/model", "switch model"),
    ("/theme", "switch theme (dark/light)"),
    ("/rewind", "rewind to a previous turn"),
    ("/export", "export session to HTML"),
    ("/cost", "show token & cost meter"),
    ("/exit", "exit the app"),
)


def build_monoshell_logo(theme: TuiTheme = DARK_THEME, version: str = __version__) -> Align:
    """Build the centered two-tone MONOSHELL block logo with version right-aligned below."""
    lines: list[Text] = []
    for left, right in zip(_LOGO_MONO, _LOGO_SHELL, strict=True):
        row = Text()
        row.append(left, style=theme.mono_color)
        row.append(right, style=theme.shell_color)
        lines.append(row)

    total_width = len(_LOGO_MONO[0]) + len(_LOGO_SHELL[0])
    ver_label = f"v{version}"
    ver_line = Text(ver_label.rjust(total_width), style=theme.muted)
    lines.append(ver_line)
    return Align.center(Group(*lines))


def build_commands_block(theme: TuiTheme = DARK_THEME) -> Align:
    """Build the centered slash-commands cheatsheet matching OpenCode's welcome screen."""
    table = Table.grid(padding=(0, 2))
    table.add_column(justify="left", style=theme.text_color)
    table.add_column(justify="left", style=theme.muted)
    for cmd, desc in QUICK_COMMANDS:
        table.add_row(cmd, desc)
    return Align.center(table)


def build_prompt_box(
    theme: TuiTheme,
    mode: str,
    model: str,
    provider: str,
    placeholder: str = 'Ask anything...  "Summarize this repository"',
) -> Align:
    """Build the OpenCode-style input card with left accent bar and model/keybind footer."""
    box_lines = Text()
    box_lines.append("┃ ", style=theme.accent)
    box_lines.append("> ", style=theme.accent)
    box_lines.append(placeholder, style=theme.muted)
    box_lines.append("\n")
    box_lines.append("┃ ", style=theme.accent)
    box_lines.append(mode, style=theme.accent)
    box_lines.append(f"  {model}", style=f"bold {theme.text_color}")
    box_lines.append(f" · {provider}", style=theme.muted)

    card = Panel(
        box_lines,
        border_style="bright_black" if theme.name == "dark" else "grey70",
        style=theme.box_bg,
        width=74,
        padding=(0, 1),
    )

    hints = Text()
    hints.append("tab ", style=f"bold {theme.text_color}")
    hints.append("switch mode   ", style=theme.muted)
    hints.append("ctrl+p ", style=f"bold {theme.text_color}")
    hints.append("commands   ", style=theme.muted)
    hints.append("enter ", style=f"bold {theme.text_color}")
    hints.append("send", style=theme.muted)

    return Align.center(Group(card, Align.right(hints, width=74)))


def build_status_bar(workspace: Path, version: str = __version__, theme: TuiTheme = DARK_THEME) -> Table:
    """Build the bottom status bar with workspace path on left and version on right."""
    bar = Table.grid(expand=True)
    bar.add_column(justify="left", style=theme.muted)
    bar.add_column(justify="right", style=theme.muted)
    bar.add_row(str(workspace), f"v{version}")
    return bar


def render_welcome_screen(
    console: Console,
    workspace: Path,
    model: str,
    provider: str,
    mode: str = "Build",
    theme: TuiTheme = DARK_THEME,
) -> None:
    """Render the full OpenCode-style MONOSHELL welcome screen."""
    console.print()
    console.print(build_monoshell_logo(theme=theme, version=__version__))
    console.print()
    console.print(build_commands_block(theme=theme))
    console.print()
    console.print(build_prompt_box(theme=theme, mode=mode, model=model, provider=provider))
    console.print()
    console.print(build_status_bar(workspace=workspace, version=__version__, theme=theme))
    console.print()
