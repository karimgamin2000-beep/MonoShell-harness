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
