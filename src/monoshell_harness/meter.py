"""Turn meter tracking context size, tokens, cached tokens, cost, and elapsed time."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from .providers.base import UsageStats


@dataclass(frozen=True)
class ModelPricing:
    """Per-million token pricing and context window metadata for a model."""

    input_per_million: float
    output_per_million: float
    cached_per_million: float
    context_window: int = 128_000


DEFAULT_PRICING = ModelPricing(
    input_per_million=1.0,
    output_per_million=4.0,
    cached_per_million=0.25,
    context_window=128_000,
)

MODEL_PRICING: dict[str, ModelPricing] = {
    # OpenAI
    "gpt-4.1": ModelPricing(2.0, 8.0, 0.50, 1_047_576),
    "gpt-4.1-mini": ModelPricing(0.40, 1.60, 0.10, 1_047_576),
    "gpt-4.1-nano": ModelPricing(0.10, 0.40, 0.025, 1_047_576),
    "gpt-4o": ModelPricing(2.50, 10.0, 1.25, 128_000),
    "gpt-4o-mini": ModelPricing(0.15, 0.60, 0.075, 128_000),
    "o3": ModelPricing(2.0, 8.0, 0.50, 200_000),
    "o4-mini": ModelPricing(1.10, 4.40, 0.275, 200_000),
    # Gemini
    "gemini-2.5-flash": ModelPricing(0.15, 0.60, 0.0375, 1_048_576),
    "gemini-2.5-pro": ModelPricing(1.25, 10.0, 0.3125, 1_048_576),
    "gemini-2.0-flash": ModelPricing(0.10, 0.40, 0.025, 1_048_576),
    # Anthropic
    "claude-sonnet-4-20250514": ModelPricing(3.0, 15.0, 0.30, 200_000),
    "claude-opus-4-20250514": ModelPricing(15.0, 75.0, 1.50, 200_000),
    "claude-3-7-sonnet-20250219": ModelPricing(3.0, 15.0, 0.30, 200_000),
    "claude-3-5-sonnet-20241022": ModelPricing(3.0, 15.0, 0.30, 200_000),
    "claude-3-5-haiku-20241022": ModelPricing(0.80, 4.0, 0.08, 200_000),
    # OpenRouter common defaults
    "openai/gpt-4.1": ModelPricing(2.0, 8.0, 0.50, 1_047_576),
    "anthropic/claude-sonnet-4": ModelPricing(3.0, 15.0, 0.30, 200_000),
    "google/gemini-2.5-flash": ModelPricing(0.15, 0.60, 0.0375, 1_048_576),
    "deepseek/deepseek-chat": ModelPricing(0.27, 1.10, 0.07, 128_000),
}

PROVIDER_DEFAULT_PRICING: dict[str, ModelPricing] = {
    "openai": MODEL_PRICING["gpt-4.1"],
    "gemini": MODEL_PRICING["gemini-2.5-flash"],
    "anthropic": MODEL_PRICING["claude-sonnet-4-20250514"],
    "openrouter": MODEL_PRICING["openai/gpt-4.1"],
    "ollama": ModelPricing(0.0, 0.0, 0.0, 32_768),
    "groq": ModelPricing(0.59, 0.79, 0.0, 128_000),
}


def get_model_pricing(model: str | None = None, provider: str | None = None) -> ModelPricing:
    """Resolve pricing metadata by exact model name, normalized suffix, or provider default."""
    if model:
        normalized = model.strip().lower()
        if normalized in MODEL_PRICING:
            return MODEL_PRICING[normalized]
        # Match OpenRouter-prefixed or versioned names by substring/prefix
        short_name = normalized.split("/", 1)[-1]
        if short_name in MODEL_PRICING:
            return MODEL_PRICING[short_name]
        for key, pricing in MODEL_PRICING.items():
            if normalized.startswith(key) or short_name.startswith(key):
                return pricing
    if provider:
        prov = provider.strip().lower()
        if prov in PROVIDER_DEFAULT_PRICING:
            return PROVIDER_DEFAULT_PRICING[prov]
    return DEFAULT_PRICING


@dataclass
class TurnMeter:
    """Tracks per-session usage and formats the one-line meter appended after each turn."""

    input_cost_per_million: float = 1.0
    output_cost_per_million: float = 4.0
    cached_cost_per_million: float = 0.25
    context_window: int = 128_000
    model: str | None = None

    def __post_init__(self) -> None:
        self.start_time = time.perf_counter()
        self.turns = 0
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cached_tokens = 0

    @classmethod
    def from_model(cls, model: str | None = None, provider: str | None = None) -> TurnMeter:
        """Create a TurnMeter configured with model/provider-aware pricing."""
        pricing = get_model_pricing(model=model, provider=provider)
        return cls(
            input_cost_per_million=pricing.input_per_million,
            output_cost_per_million=pricing.output_per_million,
            cached_cost_per_million=pricing.cached_per_million,
            context_window=pricing.context_window,
            model=model,
        )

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

    @staticmethod
    def approx_tokens(context_chars: int) -> int:
        return max(1, context_chars // 4) if context_chars else 0

    def format_context_bar(self, context_chars: int, width: int = 20) -> str:
        """Render a compact context utilization bar."""
        approx_tok = self.approx_tokens(context_chars)
        window = max(1, self.context_window)
        ratio = min(1.0, approx_tok / window)
        filled = round(ratio * width)
        bar = "█" * filled + "░" * (width - filled)
        pct = ratio * 100.0
        return f"[{bar}] {pct:.1f}% ({approx_tok:,}/{window:,} tok)"

    def format_line(self, context_chars: int) -> str:
        approx_ctx_tokens = self.approx_tokens(context_chars)
        return (
            f"[meter] turn={self.turns} | ctx≈{approx_ctx_tokens} tok ({context_chars} chars) | "
            f"in={self.total_input_tokens} (cached={self.total_cached_tokens}) out={self.total_output_tokens} | "
            f"cost≈${self.estimated_cost_usd:.4f} | elapsed={self.elapsed_seconds:.1f}s"
        )

    def summary(self, context_chars: int = 0) -> dict[str, Any]:
        """Return a JSON-serializable summary of meter metrics."""
        return {
            "model": self.model,
            "turns": self.turns,
            "context_chars": context_chars,
            "approx_context_tokens": self.approx_tokens(context_chars),
            "context_window": self.context_window,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_cached_tokens": self.total_cached_tokens,
            "estimated_cost_usd": round(self.estimated_cost_usd, 6),
            "elapsed_seconds": round(self.elapsed_seconds, 2),
        }
