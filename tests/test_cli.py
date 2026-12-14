"""Tests for CLI argument parsing and headless execution."""

from __future__ import annotations

from unittest.mock import patch

from monoshell_harness.cli import build_parser, main
from monoshell_harness.providers.base import LLMProvider, Message, ProviderResponse


class DummyHeadlessProvider(LLMProvider):
    name = "dummy"
    model = "dummy-1"

    def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
        return ProviderResponse(content="Done cleanly.", tool_calls=[])


def test_cli_parser_defaults() -> None:
    parser = build_parser()
    args = parser.parse_args(["-p", "hello", "--provider", "gemini", "--max-turns", "10"])
    assert args.prompt == "hello"
    assert args.provider == "gemini"
    assert args.max_turns == 10


def test_cli_headless_mode(tmp_path, capsys) -> None:
    with patch("monoshell_harness.cli.create_provider", return_value=DummyHeadlessProvider()):
        code = main(["--workspace", str(tmp_path), "-p", "say hi"])
    assert code == 0
    captured = capsys.readouterr()
    assert "Done cleanly." in captured.out


def test_cli_session_list_and_export_html(tmp_path, capsys) -> None:
    out_html = tmp_path / "report.html"
    with patch("monoshell_harness.cli.create_provider", return_value=DummyHeadlessProvider()):
        code = main([
            "--workspace",
            str(tmp_path),
            "--session",
            "demo-cli",
            "-p",
            "hello world",
            "--export-html",
            str(out_html),
        ])
    assert code == 0
    assert out_html.exists()
    assert "Done cleanly." in out_html.read_text(encoding="utf-8")

    # --list-sessions shows demo-cli
    code_list = main(["--workspace", str(tmp_path), "--list-sessions"])
    assert code_list == 0
    captured = capsys.readouterr()
    assert "demo-cli" in captured.out

    # Standalone --export-html on saved session
    standalone_html = tmp_path / "standalone.html"
    code_exp = main([
        "--workspace",
        str(tmp_path),
        "--session",
        "demo-cli",
        "--export-html",
        str(standalone_html),
    ])
    assert code_exp == 0
    assert standalone_html.exists()


def test_cli_config_subcommand_and_flag(tmp_path, capsys) -> None:
    code = main([
        "config",
        "--workspace",
        str(tmp_path),
        "--scope",
        "workspace",
        "--provider",
        "anthropic",
        "--model",
        "claude-sonnet-4-20250514",
        "--max-turns",
        "15",
    ])
    assert code == 0
    assert (tmp_path / ".monoshell" / "config.json").exists()

    code_show = main(["--workspace", str(tmp_path), "--config"])
    assert code_show == 0
    captured = capsys.readouterr()
    assert "anthropic" in captured.out
    assert "claude-sonnet-4-20250514" in captured.out


def test_cli_slash_commands(tmp_path) -> None:
    from rich.console import Console

    from monoshell_harness.cli import _handle_slash_command
    from monoshell_harness.harness import HarnessConfig, MonoShellHarness

    harness = MonoShellHarness(
        provider=DummyHeadlessProvider(),
        config=HarnessConfig(workspace_root=tmp_path, session_id="slash-demo"),
    )
    harness.run_task("first prompt")
    harness.run_task("second prompt")

    console = Console(record=True, width=120)
    assert _handle_slash_command("/help", harness, console) is True
    assert _handle_slash_command("/providers", harness, console) is True
    assert _handle_slash_command("/config", harness, console) is True
    assert _handle_slash_command("/cost", harness, console) is True
    assert _handle_slash_command("/sessions", harness, console) is True

    export_target = tmp_path / "slash_export.html"
    assert _handle_slash_command(f"/export {export_target}", harness, console) is True
    assert export_target.exists()

    assert _handle_slash_command("/rewind 1", harness, console) is True
    assert len(harness.session.turns) == 1

    assert _handle_slash_command("/exit", harness, console) is False

    output = console.export_text()
    assert "Supported Providers" in output
    assert "Session Cost & Context" in output
    assert "Rewound to turn 1" in output
