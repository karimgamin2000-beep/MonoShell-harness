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
