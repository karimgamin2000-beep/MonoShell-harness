"""CLI entrypoint for MonoShell-harness (`monoshell` / `msh`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .config import (
    MonoShellConfig,
    get_config_paths,
    load_config,
    resolve_effective_config,
    save_config,
)
from .export import export_session_html
from .harness import HarnessConfig, MonoShellHarness
from .providers.base import ProviderError, ToolCall
from .providers.factory import DEFAULT_MODELS, create_provider, list_supported_providers
from .security.models import PolicyViolationError
from .session import SessionManager
from .tui import DARK_THEME, THEMES, TuiTheme, render_welcome_screen


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="monoshell",
        description="MonoShell-harness: a minimalist, secure-by-design single-tool coding agent harness.",
    )
    parser.add_argument("-p", "--prompt", help="Run a single task headlessly and print the final answer to stdout.")
    parser.add_argument("-c", "--continue", dest="resume", action="store_true", help="Resume previous session transcript.")
    parser.add_argument("--session", help="Load or create a persistent session by ID (or 'latest').")
    parser.add_argument("--list-sessions", action="store_true", help="List saved sessions in the workspace and exit.")
    parser.add_argument("--export-html", metavar="PATH", help="Export the session to a self-contained HTML file.")
    parser.add_argument("--config", action="store_true", help="Show effective configuration and config file paths, then exit.")
    parser.add_argument("--provider", help="LLM provider (openai, openrouter, groq, ollama, openai-compat, gemini, anthropic).")
    parser.add_argument("--model", help="Model name override.")
    parser.add_argument("--api-base", help="Custom OpenAI-compatible base URL.")
    parser.add_argument("--workspace", default=".", help="Workspace root directory (default: current directory).")
    parser.add_argument("--max-turns", type=int, default=None, help="Maximum autonomous turns per task (default: 25).")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command")
    cfg_parser = subparsers.add_parser("config", help="Inspect or update MonoShell configuration.")
    cfg_parser.add_argument("--workspace", default=argparse.SUPPRESS, help="Workspace root directory.")
    cfg_parser.add_argument("--scope", choices=["workspace", "user"], default="workspace", help="Target config file scope.")
    cfg_parser.add_argument("--provider", help="Set default provider.")
    cfg_parser.add_argument("--model", help="Set default model.")
    cfg_parser.add_argument("--api-base", help="Set default API base URL.")
    cfg_parser.add_argument("--max-turns", type=int, help="Set default max turns.")
    cfg_parser.add_argument("--auto-compact-threshold", type=int, help="Set auto-compact character threshold.")
    cfg_parser.add_argument("--show", action="store_true", help="Display effective configuration.")
    return parser


def _print_sessions(manager: SessionManager, console: Console, active_id: str | None = None) -> None:
    sessions = manager.list_sessions()
    if not sessions:
        console.print("[dim]No saved sessions found.[/dim]")
        return

    table = Table(title="Saved Sessions", show_lines=False)
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Name")
    table.add_column("Provider / Model")
    table.add_column("Turns", justify="right")
    table.add_column("Msgs", justify="right")
    table.add_column("Updated", style="dim")

    for s in sessions:
        sid = f"* {s.session_id}" if active_id and s.session_id == active_id else s.session_id
        prov_model = f"{s.provider or '-'}/{s.model or '-'}"
        table.add_row(
            sid,
            s.name or "-",
            prov_model,
            str(s.turn_count),
            str(s.message_count),
            s.updated_at or "-",
        )
    console.print(table)


def _print_config(workspace: Path, cfg: MonoShellConfig, console: Console) -> None:
    paths = get_config_paths(workspace_root=workspace)
    table = Table(title="MonoShell Configuration", show_header=False)
    table.add_column("Key", style="cyan", no_wrap=True)
    table.add_column("Value")
    table.add_row("provider", str(cfg.provider or "(env/default: openai)"))
    table.add_row("model", str(cfg.model or "(env/provider default)"))
    table.add_row("api_base", str(cfg.api_base or "(default)"))
    table.add_row("max_turns", str(cfg.max_turns))
    table.add_row("auto_compact_threshold", str(cfg.auto_compact_threshold if cfg.auto_compact_threshold is not None else "disabled"))
    for scope, path in paths.items():
        status = "exists" if path.exists() else "not created"
        table.add_row(f"{scope} config", f"{path} ({status})")
    console.print(table)


def _print_providers(console: Console, active_provider: str | None = None) -> None:
    table = Table(title="Supported Providers")
    table.add_column("Provider", style="cyan", no_wrap=True)
    table.add_column("Default Model")
    table.add_column("Status")
    for name in list_supported_providers():
        marker = "[green]active[/green]" if active_provider == name else ""
        table.add_row(name, DEFAULT_MODELS.get(name, "-"), marker)
    console.print(table)


def _print_cost(harness: MonoShellHarness, console: Console) -> None:
    ctx_chars = harness.memory.context_char_count(harness.messages)
    summary = harness.meter.summary(ctx_chars)
    bar = harness.meter.format_context_bar(ctx_chars)
    console.print(
        Panel.fit(
            f"Context: {bar}\n"
            f"Turns: [bold]{summary['turns']}[/bold] | "
            f"Input: [bold]{summary['total_input_tokens']:,}[/bold] tok "
            f"(cached: {summary['total_cached_tokens']:,}) | "
            f"Output: [bold]{summary['total_output_tokens']:,}[/bold] tok\n"
            f"Estimated cost: [bold green]${summary['estimated_cost_usd']:.6f}[/bold green] | "
            f"Elapsed: {summary['elapsed_seconds']:.1f}s",
            title="Session Cost & Context",
            border_style="cyan",
        )
    )


def _run_config_subcommand(args: argparse.Namespace, workspace: Path, console: Console) -> int:
    has_updates = any(
        getattr(args, attr, None) is not None
        for attr in ("provider", "model", "api_base", "max_turns", "auto_compact_threshold")
    )
    if has_updates:
        current = load_config(workspace_root=workspace)
        updated = MonoShellConfig(
            provider=args.provider if args.provider is not None else current.provider,
            model=args.model if args.model is not None else current.model,
            api_base=args.api_base if args.api_base is not None else current.api_base,
            max_turns=args.max_turns if args.max_turns is not None else current.max_turns,
            auto_compact_threshold=(
                args.auto_compact_threshold
                if args.auto_compact_threshold is not None
                else current.auto_compact_threshold
            ),
        )
        saved_path = save_config(updated, workspace_root=workspace, scope=args.scope)
        console.print(f"[green]Saved {args.scope} config to {saved_path}[/green]")

    effective = load_config(workspace_root=workspace)
    _print_config(workspace, effective, console)
    return 0


def _handle_slash_command(
    cmd: str,
    harness: MonoShellHarness,
    console: Console,
    ui_state: dict[str, object] | None = None,
) -> bool:
    """Handle interactive slash commands. Returns False if the user wants to exit."""
    parts = cmd.strip().split(maxsplit=1)
    verb = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if verb in {"/exit", "/quit"}:
        return False
    if verb == "/help":
        console.print(
            "Commands: `/help`, `/new`, `/theme [dark|light]`, `/model <name>`, "
            "`/provider <name>`, `/providers`, `/sessions`, `/rewind <turn>`, "
            "`/export [path]`, `/cost`, `/meter`, `/config`, `/clear`, `/exit`"
        )
        return True
    if verb == "/new":
        harness.clear_session()
        harness.session = harness.session_manager.create_session(
            provider=harness.provider.name,
            model=harness.provider.model,
        )
        console.print(f"[green]Started new session '{harness.session.session_id}'.[/green]")
        if ui_state is not None:
            theme = ui_state.get("theme", DARK_THEME)
            mode = str(ui_state.get("mode", "Build"))
            if isinstance(theme, TuiTheme):
                render_welcome_screen(
                    console,
                    workspace=harness.config.workspace_root,
                    model=harness.provider.model,
                    provider=harness.provider.name,
                    mode=mode,
                    theme=theme,
                )
        return True
    if verb == "/theme":
        if ui_state is None:
            console.print("[dim]Theme switching is available in interactive mode.[/dim]")
            return True
        current_theme = ui_state.get("theme", DARK_THEME)
        target_name = arg.lower() if arg else ("light" if isinstance(current_theme, TuiTheme) and current_theme.name == "dark" else "dark")
        if target_name not in THEMES:
            console.print(f"[yellow]Unknown theme '{target_name}'. Choose 'dark' or 'light'.[/yellow]")
            return True
        ui_state["theme"] = THEMES[target_name]
        mode = str(ui_state.get("mode", "Build"))
        render_welcome_screen(
            console,
            workspace=harness.config.workspace_root,
            model=harness.provider.model,
            provider=harness.provider.name,
            mode=mode,
            theme=THEMES[target_name],
        )
        return True
    if verb == "/meter":
        ctx_chars = harness.memory.context_char_count(harness.messages)
        console.print(harness.meter.format_line(ctx_chars))
        return True
    if verb == "/cost":
        _print_cost(harness, console)
        return True
    if verb == "/config":
        effective = resolve_effective_config(
            harness.config.workspace_root,
            provider=harness.provider.name,
            model=harness.provider.model,
            api_base=getattr(harness.provider, "api_base", None),
            max_turns=harness.config.max_turns,
            auto_compact_threshold=harness.config.auto_compact_threshold,
        )
        _print_config(harness.config.workspace_root, effective, console)
        return True
    if verb == "/providers":
        _print_providers(console, active_provider=harness.provider.name)
        return True
    if verb == "/sessions":
        if not arg:
            _print_sessions(harness.session_manager, console, active_id=harness.session.session_id)
        else:
            try:
                loaded = harness.load_session(arg)
                console.print(f"[green]Loaded session '{harness.session.session_id}' ({loaded} messages).[/green]")
            except (FileNotFoundError, ValueError) as exc:
                console.print(f"[red]{exc}[/red]")
        return True
    if verb == "/rewind":
        if not arg:
            console.print("[yellow]Usage: /rewind <turn_index>[/yellow]")
            return True
        try:
            turn_idx = int(arg)
            remaining = harness.rewind(turn_idx)
            console.print(f"[green]Rewound to turn {turn_idx} ({remaining} messages remaining).[/green]")
        except ValueError as exc:
            console.print(f"[red]Rewind failed: {exc}[/red]")
        return True
    if verb == "/export":
        out_path = Path(arg) if arg else None
        try:
            exported = harness.export_html(output_path=out_path)
            console.print(f"[green]Exported session to {exported}[/green]")
        except (OSError, ValueError) as exc:
            console.print(f"[red]Export failed: {exc}[/red]")
        return True
    if verb == "/clear":
        harness.clear_session()
        console.print("[green]Session transcript cleared.[/green]")
        return True
    if verb == "/model":
        if not arg:
            console.print(f"Current model: [bold]{harness.provider.model}[/bold]")
        else:
            harness.provider = create_provider(
                provider=harness.provider.name,
                model=arg,
                api_base=getattr(harness.provider, "api_base", None),
            )
            console.print(f"Switched model to [bold]{arg}[/bold].")
        return True
    if verb == "/provider":
        if not arg:
            console.print(f"Current provider: [bold]{harness.provider.name}[/bold]")
        else:
            try:
                harness.provider = create_provider(provider=arg)
                console.print(
                    f"Switched provider to [bold]{harness.provider.name}[/bold] ({harness.provider.model})."
                )
            except ProviderError as exc:
                console.print(f"[red]{exc}[/red]")
        return True

    console.print(f"[yellow]Unknown command: {verb}. Type /help for options.[/yellow]")
    return True


def run_interactive(harness: MonoShellHarness, console: Console) -> int:
    ui_state: dict[str, object] = {"theme": DARK_THEME, "mode": "Build"}
    render_welcome_screen(
        console,
        workspace=harness.config.workspace_root,
        model=harness.provider.model,
        provider=harness.provider.name,
        mode=str(ui_state["mode"]),
        theme=DARK_THEME,
    )

    prompt_fn = None
    if sys.stdin.isatty():
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.formatted_text import HTML
            from prompt_toolkit.key_binding import KeyBindings

            kb = KeyBindings()

            @kb.add("c-p")
            def _show_commands(event: object) -> None:
                _ = event
                _handle_slash_command("/help", harness, console, ui_state=ui_state)

            @kb.add("tab")
            def _toggle_mode(event: object) -> None:
                _ = event
                ui_state["mode"] = "Plan" if ui_state["mode"] == "Build" else "Build"

            def _toolbar() -> HTML:
                mode = str(ui_state["mode"])
                return HTML(
                    f"<b>{mode}</b> · {harness.provider.model} · {harness.provider.name}"
                    f"  |  <i>tab</i> mode · <i>ctrl+p</i> commands · <i>enter</i> send"
                    f"  |  {harness.config.workspace_root}  v{__version__}"
                )

            session = PromptSession(key_bindings=kb, bottom_toolbar=_toolbar)
            prompt_fn = lambda: session.prompt(HTML("<ansibrightblue><b>┃ &gt; </b></ansibrightblue>"))
        except (ImportError, OSError):
            prompt_fn = None

    while True:
        try:
            user_input = prompt_fn() if prompt_fn else input("┃ > ")
        except (EOFError, KeyboardInterrupt):
            console.print("\nBye.")
            return 0

        text = user_input.strip()
        if not text:
            continue
        if text.startswith("/"):
            if not _handle_slash_command(text, harness, console, ui_state=ui_state):
                return 0
            continue

        try:
            with console.status("[bold cyan]MonoShell thinking...[/bold cyan]", spinner="dots"):
                reply = harness.run_task(text)
            console.print(Markdown(reply))
        except ProviderError as exc:
            console.print(f"[red]Provider error:[/red] {exc}")
        except KeyboardInterrupt:
            console.print("\n[yellow]Task interrupted.[/yellow]")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).resolve()
    if not workspace.exists() or not workspace.is_dir():
        print(f"Error: workspace does not exist: {workspace}", file=sys.stderr)
        return 2

    console = Console()
    err_console = Console(stderr=True)

    if getattr(args, "command", None) == "config":
        return _run_config_subcommand(args, workspace, console)

    effective_cfg = resolve_effective_config(
        workspace_root=workspace,
        provider=args.provider,
        model=args.model,
        api_base=args.api_base,
        max_turns=args.max_turns,
    )

    if args.config:
        _print_config(workspace, effective_cfg, console)
        return 0

    if args.list_sessions:
        _print_sessions(SessionManager(workspace), console)
        return 0

    if args.export_html and args.prompt is None:
        manager = SessionManager(workspace)
        target_session_id = args.session or "latest"
        try:
            session_data = manager.load_session(target_session_id)
        except (FileNotFoundError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        try:
            exported = export_session_html(
                session_data,
                output_path=Path(args.export_html),
                workspace_root=workspace,
            )
        except (PolicyViolationError, OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        console.print(f"Exported session '{session_data.session_id}' to {exported}")
        return 0

    try:
        provider = create_provider(
            provider=effective_cfg.provider,
            model=effective_cfg.model,
            api_base=effective_cfg.api_base,
        )
    except ProviderError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    def _on_tool_call(tc: ToolCall, output: str) -> None:
        actions = tc.arguments.get("actions", [])
        kinds = ", ".join(str(a.get("type", "?")) for a in actions) if isinstance(actions, list) else "?"
        err_console.print(f"[dim]→ {tc.name}({kinds})[/dim]")

    def _on_meter(line: str) -> None:
        err_console.print(f"[dim]{line}[/dim]")

    requested_session_id = None if args.session == "latest" else args.session
    harness_cfg = HarnessConfig.from_monoshell_config(
        workspace,
        effective_cfg,
        session_id=requested_session_id,
    )
    harness = MonoShellHarness(
        provider=provider,
        config=harness_cfg,
        on_tool_call=_on_tool_call,
        on_meter=_on_meter,
    )

    if args.session == "latest":
        try:
            loaded = harness.load_session("latest")
            err_console.print(f"[dim]Loaded latest session '{harness.session.session_id}' ({loaded} messages)[/dim]")
        except FileNotFoundError:
            err_console.print(f"[dim]No latest session found; started '{harness.session.session_id}'[/dim]")
    elif args.resume:
        loaded = harness.load_previous_session()
        err_console.print(f"[dim]Resumed {loaded} messages from {harness.memory.rel_path}[/dim]")

    if args.prompt is not None:
        try:
            reply = harness.run_task(args.prompt)
            print(reply)
            if args.export_html:
                exported = harness.export_html(output_path=Path(args.export_html))
                err_console.print(f"[dim]Exported session to {exported}[/dim]")
            return 0
        except ProviderError as exc:
            print(f"Provider error: {exc}", file=sys.stderr)
            return 1

    return run_interactive(harness, console)
