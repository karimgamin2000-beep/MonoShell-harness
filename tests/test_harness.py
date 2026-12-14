"""End-to-end tests for MonoShellHarness agent loop."""

from __future__ import annotations

from monoshell_harness.harness import HarnessConfig, MonoShellHarness
from monoshell_harness.providers.base import (
    LLMProvider,
    Message,
    ProviderResponse,
    ToolCall,
    UsageStats,
)


class FakeProvider(LLMProvider):
    name = "fake"
    model = "fake-frontier-1"

    def __init__(self, responses: list[ProviderResponse]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
        resp = self._responses[self.calls]
        self.calls += 1
        return resp


def test_harness_executes_tool_plan_and_finishes(tmp_path) -> None:
    provider = FakeProvider(
        [
            ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="call_1",
                        name="monoshell",
                        arguments={
                            "actions": [
                                {"type": "write_file", "path": "note.txt", "content": "autonomous"},
                                {"type": "read_file", "path": "note.txt"},
                            ]
                        },
                    )
                ],
                usage=UsageStats(input_tokens=100, output_tokens=30),
            ),
            ProviderResponse(
                content="Created note.txt with content 'autonomous'.",
                tool_calls=[],
                usage=UsageStats(input_tokens=150, output_tokens=20),
            ),
        ]
    )

    meter_lines: list[str] = []
    harness = MonoShellHarness(
        provider=provider,
        config=HarnessConfig(workspace_root=tmp_path, max_turns=5),
        on_meter=meter_lines.append,
    )
    reply = harness.run_task("Create note.txt")

    assert "note.txt" in reply
    assert (tmp_path / "note.txt").read_text(encoding="utf-8") == "autonomous"
    assert (tmp_path / ".monoshell" / "transcript.json").exists()
    assert len(meter_lines) == 2
    assert "turn=1" in meter_lines[0]
    assert "turn=2" in meter_lines[1]


def test_harness_blocks_raw_shell_and_reports_policy_error_to_model(tmp_path) -> None:
    provider = FakeProvider(
        [
            ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="call_bad",
                        name="monoshell",
                        arguments={"command": "cat .env && whoami"},
                    )
                ],
            ),
            ProviderResponse(
                content="Stopped because raw shell is forbidden.",
                tool_calls=[],
            ),
        ]
    )

    harness = MonoShellHarness(provider=provider, config=HarnessConfig(workspace_root=tmp_path))
    reply = harness.run_task("Try raw shell")
    assert "forbidden" in reply
    tool_msgs = [m for m in harness.messages if m.role == "tool"]
    assert len(tool_msgs) == 1
    assert "PolicyViolationError" in tool_msgs[0].content
