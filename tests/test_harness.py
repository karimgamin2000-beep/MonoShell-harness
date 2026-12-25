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


def test_harness_session_rewind_export_and_compaction(tmp_path) -> None:
    from monoshell_harness.config import MonoShellConfig

    provider = FakeProvider(
        [
            ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="c1",
                        name="monoshell",
                        arguments={"actions": [{"type": "write_file", "path": "x.txt", "content": "turn1"}]},
                    )
                ],
                usage=UsageStats(input_tokens=50, output_tokens=10),
            ),
            ProviderResponse(content="Turn 1 complete.", tool_calls=[]),
            ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="c2",
                        name="monoshell",
                        arguments={"actions": [{"type": "write_file", "path": "x.txt", "content": "turn2", "overwrite": True}]},
                    )
                ],
                usage=UsageStats(input_tokens=60, output_tokens=10),
            ),
            ProviderResponse(content="Turn 2 complete.", tool_calls=[]),
        ]
    )

    cfg = MonoShellConfig(provider="fake", model="fake-1", max_turns=5)
    harness_cfg = HarnessConfig.from_monoshell_config(tmp_path, cfg, session_id="work-1")
    harness = MonoShellHarness(provider=provider, config=harness_cfg)

    assert harness.run_task("Write v1") == "Turn 1 complete."
    assert (tmp_path / "x.txt").read_text(encoding="utf-8") == "turn1"

    assert harness.run_task("Write v2") == "Turn 2 complete."
    assert (tmp_path / "x.txt").read_text(encoding="utf-8") == "turn2"

    html_path = harness.export_html(tmp_path / "session.html")
    assert html_path.exists()
    assert "Turn 2 complete." in html_path.read_text(encoding="utf-8")

    # Rewind to turn 1 restores x.txt to turn1
    msg_count = harness.rewind(1, restore_files=True)
    assert msg_count > 0
    assert (tmp_path / "x.txt").read_text(encoding="utf-8") == "turn1"

    # Load session into a fresh harness instance
    harness2 = MonoShellHarness(provider=provider, config=HarnessConfig(workspace_root=tmp_path))
    loaded_count = harness2.load_session("work-1")
    assert loaded_count == msg_count
    assert harness2.compact_history(keep_recent=2) <= loaded_count


def test_harness_interrupt_preserves_session_and_rewind(tmp_path) -> None:
    import pytest

    from monoshell_harness.providers.base import ProviderError

    class InterruptingProvider(LLMProvider):
        name = "fake"
        model = "fake-1"

        def __init__(self) -> None:
            self.calls = 0

        def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
            self.calls += 1
            if self.calls == 1:
                return ProviderResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="c1",
                            name="monoshell",
                            arguments={"actions": [{"type": "write_file", "path": "a.txt", "content": "dirty"}]},
                        )
                    ],
                )
            raise ProviderError("Network dropped")

    (tmp_path / "a.txt").write_text("clean", encoding="utf-8")
    harness = MonoShellHarness(
        provider=InterruptingProvider(),
        config=HarnessConfig(workspace_root=tmp_path, session_id="int-1"),
    )

    with pytest.raises(ProviderError):
        harness.run_task("Modify a.txt")

    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "dirty"
    assert len(harness.session.turns) == 1
    assert all(not (m.role == "assistant" and m.tool_calls and m is harness.messages[-1]) for m in harness.messages)

    harness.rewind(0, restore_files=True)
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "clean"


def test_manual_and_auto_compaction_preserve_rewind_and_no_orphan_tool_calls(tmp_path) -> None:
    import pytest

    from monoshell_harness.providers.base import ProviderError

    provider = FakeProvider(
        [
            # Turn 1: writes f.txt -> v1
            ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="c1",
                        name="monoshell",
                        arguments={"actions": [{"type": "write_file", "path": "f.txt", "content": "v1"}]},
                    )
                ],
            ),
            ProviderResponse(content="Turn 1 done.", tool_calls=[]),
            # Turn 2: writes f.txt -> v2
            ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="c2",
                        name="monoshell",
                        arguments={"actions": [{"type": "write_file", "path": "f.txt", "content": "v2", "overwrite": True}]},
                    )
                ],
            ),
            ProviderResponse(content="Turn 2 done.", tool_calls=[]),
            # Turn 3: writes f.txt -> v3
            ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="c3",
                        name="monoshell",
                        arguments={"actions": [{"type": "write_file", "path": "f.txt", "content": "v3", "overwrite": True}]},
                    )
                ],
            ),
            ProviderResponse(content="Turn 3 done.", tool_calls=[]),
        ]
    )

    harness = MonoShellHarness(
        provider=provider,
        config=HarnessConfig(workspace_root=tmp_path, session_id="compact-rewind"),
    )
    assert harness.run_task("t1") == "Turn 1 done."
    assert harness.run_task("t2") == "Turn 2 done."
    assert harness.run_task("t3") == "Turn 3 done."
    assert len(harness.messages) == 12

    # Compact keeping 5 recent messages (lands inside Turn 2's tool response -> backs up to assistant(c2))
    new_len = harness.compact_history(keep_recent=5)
    assert new_len < 12
    assert len(harness.session.messages) == new_len

    # Rewind to turn 1 must NOT include Turn 2's assistant(tool_calls) as an orphan
    rem1 = harness.rewind(1, restore_files=True)
    assert (tmp_path / "f.txt").read_text(encoding="utf-8") == "v1"
    assert rem1 == 1
    assert all(not (m.role == "assistant" and m.tool_calls) for m in harness.messages)

    # Now test auto-compaction mid-task followed by an interruption (must not leave orphan tool call)
    class AutoCompactInterruptProvider(LLMProvider):
        name = "fake"
        model = "fake-1"

        def __init__(self) -> None:
            self.calls = 0

        def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
            self.calls += 1
            if self.calls == 1:
                return ProviderResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="ac1",
                            name="monoshell",
                            arguments={"actions": [{"type": "write_file", "path": "g.txt", "content": "A" * 200}]},
                        )
                    ],
                )
            if self.calls == 2:
                # After auto-compaction fires, simulate a model tool call that gets interrupted
                raise ProviderError("Disconnected after auto-compact")
            return ProviderResponse(content="unreachable", tool_calls=[])

    harness2 = MonoShellHarness(
        provider=AutoCompactInterruptProvider(),
        config=HarnessConfig(
            workspace_root=tmp_path,
            session_id="auto-compact-int",
            auto_compact_threshold=100,
        ),
    )
    # Seed 2 prior turns so history shrinks on auto-compact
    harness2.messages = [
        Message(role="user", content="seed 1 " + "x" * 60),
        Message(role="assistant", content="seed reply 1"),
        Message(role="user", content="seed 2 " + "y" * 60),
        Message(role="assistant", content="seed reply 2"),
    ]
    from monoshell_harness.session import TurnSnapshot

    harness2.session.turns = [
        TurnSnapshot(turn_index=1, start_message_count=0, end_message_count=2, user_prompt="seed 1"),
        TurnSnapshot(turn_index=2, start_message_count=2, end_message_count=4, user_prompt="seed 2"),
    ]

    with pytest.raises(ProviderError):
        harness2.run_task("trigger auto compact")

    assert harness2.session.turns[-1].turn_index == 3
    assert harness2.session.turns[-1].end_message_count == len(harness2.messages)
    # Every assistant(tool_calls) in messages must have matching tool messages
    for idx, msg in enumerate(harness2.messages):
        if msg.role == "assistant" and msg.tool_calls:
            expected = {tc.id for tc in msg.tool_calls}
            got = {m.tool_call_id for m in harness2.messages[idx + 1 :] if m.role == "tool"}
            assert expected.issubset(got)

    # Also test interruption AFTER assistant(tool_calls) is appended following auto-compact
    class InterruptDuringToolProvider(LLMProvider):
        name = "fake"
        model = "fake-1"

        def __init__(self) -> None:
            self.calls = 0

        def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
            self.calls += 1
            if self.calls == 1:
                return ProviderResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="t_ok",
                            name="monoshell",
                            arguments={"actions": [{"type": "write_file", "path": "h.txt", "content": "B" * 200}]},
                        )
                    ],
                )
            return ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="t_int",
                        name="monoshell",
                        arguments={"actions": [{"type": "write_file", "path": "h2.txt", "content": "C"}]},
                    )
                ],
            )

    harness3 = MonoShellHarness(
        provider=InterruptDuringToolProvider(),
        config=HarnessConfig(
            workspace_root=tmp_path,
            session_id="auto-compact-int2",
            auto_compact_threshold=100,
        ),
    )
    harness3.messages = [
        Message(role="user", content="p1 " + "x" * 60),
        Message(role="assistant", content="r1"),
        Message(role="user", content="p2 " + "y" * 60),
        Message(role="assistant", content="r2"),
        Message(role="user", content="p3 " + "z" * 60),
        Message(role="assistant", content="r3"),
        Message(role="user", content="p4 " + "w" * 60),
        Message(role="assistant", content="r4"),
    ]

    def _boom_exec(tc, turn_index):
        if tc.id == "t_int":
            raise KeyboardInterrupt()
        return "ok"

    harness3._execute_tool_call = _boom_exec  # type: ignore[method-assign]
    with pytest.raises(KeyboardInterrupt):
        harness3.run_task("interrupt after compact")

    for idx, msg in enumerate(harness3.messages):
        if msg.role == "assistant" and msg.tool_calls:
            expected = {tc.id for tc in msg.tool_calls}
            got = {m.tool_call_id for m in harness3.messages[idx + 1 :] if m.role == "tool"}
            assert expected.issubset(got)


def test_turn1_interrupt_drops_unanswered_user_message_and_max_turns_closes_turn(tmp_path) -> None:
    import pytest

    from monoshell_harness.memory import TranscriptMemory
    from monoshell_harness.providers.base import ProviderError

    class FailOnceProvider(LLMProvider):
        name = "fake"
        model = "fake-1"

        def __init__(self) -> None:
            self.calls = 0

        def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
            self.calls += 1
            if self.calls == 1:
                raise ProviderError("temporary outage")
            return ProviderResponse(content="recovered", tool_calls=[])

    harness = MonoShellHarness(
        provider=FailOnceProvider(),
        config=HarnessConfig(workspace_root=tmp_path, session_id="turn1-fail"),
    )
    with pytest.raises(ProviderError):
        harness.run_task("first prompt")

    assert harness.messages == []
    assert harness.session.turns == []

    reply = harness.run_task("second prompt")
    assert reply == "recovered"
    assert [m.role for m in harness.messages] == ["user", "assistant"]

    # max_turns reached must append an assistant message closing the turn
    always_tool = FakeProvider(
        [
            ProviderResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="loop_1",
                        name="monoshell",
                        arguments={"actions": [{"type": "list_dir", "path": "."}]},
                    )
                ],
            )
        ]
    )
    harness_max = MonoShellHarness(
        provider=always_tool,
        config=HarnessConfig(workspace_root=tmp_path, session_id="max-turns-close", max_turns=1),
    )
    max_reply = harness_max.run_task("loop forever")
    assert "Reached max_turns (1)" in max_reply
    assert harness_max.messages[-1].role == "assistant"
    assert harness_max.messages[-1].content == max_reply

    # Compaction must not leave consecutive user messages when split lands on a user message
    history = [
        Message(role="user", content="u1"),
        Message(role="assistant", content="a1"),
        Message(role="user", content="u2"),
        Message(role="assistant", content="a2"),
        Message(role="user", content="u3"),
        Message(role="assistant", content="a3"),
    ]
    compacted, split_idx = TranscriptMemory.compact_messages_with_offset(history, keep_recent=4)
    assert split_idx == 3
    assert compacted[0].role == "user"
    assert "u2" in compacted[0].content
    assert [m.role for m in compacted] == ["user", "assistant", "user", "assistant"]

