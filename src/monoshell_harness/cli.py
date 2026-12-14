"""CLI entrypoint for MonoShell-harness (`monoshell` / `msh`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from . import __version__
from .harness import HarnessConfig, MonoShellHarness
from .providers.base import ProviderError, ToolCall
from .providers.factory import create_provider


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="monoshell",
        description="MonoShell-harness: a minimalist, secure-by-design single-tool coding agent harness.",
    )
    parser.add_argument("-p", "--prompt", help="Run a single task headlessly and print the final answer to stdout.")
    parser.add_argument("-c", "--continue", dest="resume", action="store_true", help="Resume previous session transcript.")
    parser.add_argument("--provider", help="LLM provider (openai, openrouter, groq, ollama, openai-compat, gemini, anthropic).")
    parser.add_argument("--model", help="Model name override.")
    parser.add_argument("--api-base", help="Custom OpenAI-compatible base URL.")
    parser.add_argument("--workspace", default=".", help="Workspace root directory (default: current directory).")
    parser.add_argument("--max-turns", type=int, default=25, help="Maximum autonomous turns per task (default: 25).")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _handle_slash_command(cmd: str, harness: MonoShellHarness, console: Console) -> bool:
    """Handle interactive slash commands. Returns False if the user wants to exit."""
    parts = cmd.strip().split(maxsplit=1)
    verb = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if verb in {"/exit", "/quit"}:
        return False
    if verb == "/help":
        console.print(
            "Commands: `/help`, `/model <name>`, `/provider <name>`, `/meter`, `/clear`, `/exit`"
        )
        return True
    if verb == "/meter":
        ctx_chars = harness.memory.context_char_count(harness.messages)
        console.print(harness.meter.format_line(ctx_chars))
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
    console.print(
        Panel.fit(
            f"[bold cyan]MonoShell-harness[/bold cyan] v{__version__}\n"
            f"Provider: [bold]{harness.provider.name}[/bold] | Model: [bold]{harness.provider.model}[/bold]\n"
            f"Workspace: {harness.config.workspace_root}\n"
            "Type a task, or `/help` for commands.",
            border_style="cyan",
        )
    )

    prompt_fn = None
    if sys.stdin.isatty():
        try:
            from prompt_toolkit import PromptSession

            session = PromptSession()
            prompt_fn = lambda: session.prompt("monoshell> ")
        except (ImportError, OSError):
            prompt_fn = None

    while True:
        try:
            user_input = prompt_fn() if prompt_fn else input("monoshell> ")
        except (EOFError, KeyboardInterrupt):
            console.print("\nBye.")
            return 0

        text = user_input.strip()
        if not text:
            continue
        if text.startswith("/"):
            if not _handle_slash_command(text, harness, console):
                return 0
            continue

        try:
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

    try:
        provider = create_provider(
            provider=args.provider,
            model=args.model,
            api_base=args.api_base,
        )
    except ProviderError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    err_console = Console(stderr=True)

    def _on_tool_call(tc: ToolCall, output: str) -> None:
        actions = tc.arguments.get("actions", [])
        kinds = ", ".join(str(a.get("type", "?")) for a in actions) if isinstance(actions, list) else "?"
        err_console.print(f"[dim]→ {tc.name}({kinds})[/dim]")

    def _on_meter(line: str) -> None:
        err_console.print(f"[dim]{line}[/dim]")

    harness = MonoShellHarness(
        provider=provider,
        config=HarnessConfig(workspace_root=workspace, max_turns=args.max_turns),
        on_tool_call=_on_tool_call,
        on_meter=_on_meter,
    )

    if args.resume:
        loaded = harness.load_previous_session()
        err_console.print(f"[dim]Resumed {loaded} messages from {harness.memory.rel_path}[/dim]")

    if args.prompt is not None:
        try:
            reply = harness.run_task(args.prompt)
            print(reply)
            return 0
        except ProviderError as exc:
            print(f"Provider error: {exc}", file=sys.stderr)
            return 1

    return run_interactive(harness, Console())
