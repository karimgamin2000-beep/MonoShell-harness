"""Tests for TurnMeter and self-editable TranscriptMemory."""

from __future__ import annotations

import json

from monoshell_harness.memory import TranscriptMemory
from monoshell_harness.meter import TurnMeter
from monoshell_harness.providers.base import Message, UsageStats


def test_turn_meter_tracks_usage_and_formats_line() -> None:
    meter = TurnMeter(input_cost_per_million=1.0, output_cost_per_million=4.0, cached_cost_per_million=0.25)
    meter.record(UsageStats(input_tokens=1000, output_tokens=200, cached_tokens=400))
    line = meter.format_line(context_chars=800)

    assert "turn=1" in line
    assert "ctx≈200 tok (800 chars)" in line
    assert "in=1000 (cached=400) out=200" in line
    assert "cost≈$" in line


def test_transcript_memory_detects_model_self_edits(tmp_path) -> None:
    mem = TranscriptMemory(tmp_path)
    original = [
        Message(role="user", content="msg 1"),
        Message(role="assistant", content="very long noisy intermediate step"),
        Message(role="user", content="msg 2"),
    ]
    mem.save(original)

    # Simulate the model pruning its own transcript on disk
    pruned = [{"role": "user", "content": "summary of msg 1 & msg 2"}]
    mem.file_path.write_text(json.dumps(pruned), encoding="utf-8")

    synced = mem.sync_from_disk_if_edited(original)
    assert len(synced) == 1
    assert synced[0].content == "summary of msg 1 & msg 2"


def test_meter_model_aware_pricing_context_bar_and_summary() -> None:
    from monoshell_harness.meter import DEFAULT_PRICING, get_model_pricing

    gpt41 = get_model_pricing("gpt-4.1", "openai")
    assert gpt41.input_per_million == 2.0
    assert gpt41.context_window == 1_047_576

    anthropic_def = get_model_pricing("unknown-claude", "anthropic")
    assert anthropic_def.input_per_million == 3.0

    fallback = get_model_pricing("unknown-model", "unknown-provider")
    assert fallback == DEFAULT_PRICING

    meter = TurnMeter.from_model("gemini-2.5-flash", "gemini")
    meter.record(UsageStats(input_tokens=2000, output_tokens=500, cached_tokens=1000))
    bar = meter.format_context_bar(context_chars=40_000, width=10)
    assert bar.startswith("[")
    assert "/1,048,576 tok)" in bar

    summary = meter.summary(context_chars=400)
    assert summary["model"] == "gemini-2.5-flash"
    assert summary["turns"] == 1
    assert summary["total_input_tokens"] == 2000
    assert summary["context_chars"] == 400


def test_transcript_memory_compact_messages() -> None:
    msgs = [Message(role="user", content=f"step {i}") for i in range(10)]
    compacted = TranscriptMemory.compact_messages(msgs, keep_recent=4)
    assert len(compacted) == 5
    assert "[Auto-compacted 6 earlier messages" in compacted[0].content
    assert compacted[1].content == "step 6"
