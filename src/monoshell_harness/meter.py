"""Turn meter tracking context size, tokens, cached tokens, cost, and elapsed time."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .providers.base import UsageStats


@dataclass
class TurnMeter:
    """Tracks per-session usage and formats the one-line meter appended after each turn."""

    input_cost_per_million: float = 1.0
    output_cost_per_million: float = 4.0
    cached_cost_per_million: float = 0.25

    def __post_init__(self) -> None:
        self.start_time = time.perf_counter()
        self.turns = 0
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cached_tokens = 0

    def record(self, usage: UsageStats) -> None:
        self.turns += 1
        self.total_input_tokens += usage.input_tokens
        self.total_output_tokens += usage.output_tokens
        self.total_cached_tokens += usage.cached_tokens

    @property
    def elapsed_seconds(self) -> float:
        return time.perf_counter() - self.start_time

    @property
    def estimated_cost_usd(self) -> float:
        uncached_in = max(0, self.total_input_tokens - self.total_cached_tokens)
        return (
            (uncached_in * self.input_cost_per_million)
            + (self.total_cached_tokens * self.cached_cost_per_million)
            + (self.total_output_tokens * self.output_cost_per_million)
        ) / 1_000_000.0

    def format_line(self, context_chars: int) -> str:
        approx_ctx_tokens = max(1, context_chars // 4) if context_chars else 0
        return (
            f"[meter] turn={self.turns} | ctx≈{approx_ctx_tokens} tok ({context_chars} chars) | "
            f"in={self.total_input_tokens} (cached={self.total_cached_tokens}) out={self.total_output_tokens} | "
            f"cost≈${self.estimated_cost_usd:.4f} | elapsed={self.elapsed_seconds:.1f}s"
        )
