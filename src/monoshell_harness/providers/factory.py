"""Factory for instantiating LLM providers from CLI flags or environment variables."""

from __future__ import annotations

import os

from .anthropic import AnthropicProvider
from .base import LLMProvider, ProviderError
from .gemini import GeminiProvider
from .openai_compat import OpenAICompatProvider

DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4.1",
    "openrouter": "openai/gpt-4.1",
    "groq": "llama-3.3-70b-versatile",
    "ollama": "qwen2.5-coder:14b",
    "openai-compat": "gpt-4.1",
    "gemini": "gemini-2.5-flash",
    "anthropic": "claude-sonnet-4-20250514",
}

DEFAULT_BASES: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "ollama": "http://localhost:11434/v1",
    "openai-compat": "https://api.openai.com/v1",
}


def create_provider(
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    api_base: str | None = None,
) -> LLMProvider:
    """Create an LLMProvider from explicit args or environment variables."""
    prov = (provider or os.environ.get("MONOSHELL_PROVIDER") or "openai").lower().strip()
    chosen_model = model or os.environ.get("MONOSHELL_MODEL") or DEFAULT_MODELS.get(prov, "gpt-4.1")

    if prov == "gemini":
        key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        return GeminiProvider(model=chosen_model, api_key=key)

    if prov == "anthropic":
        key = api_key or os.environ.get("ANTHROPIC_API_KEY") or ""
        return AnthropicProvider(model=chosen_model, api_key=key)

    if prov in DEFAULT_BASES or prov == "openai-compat":
        env_key_map = {
            "openai": "OPENAI_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "groq": "GROQ_API_KEY",
            "ollama": "",
            "openai-compat": "OPENAI_API_KEY",
        }
        env_var = env_key_map.get(prov, "OPENAI_API_KEY")
        key = api_key or (os.environ.get(env_var, "") if env_var else "")
        base = api_base or os.environ.get("MONOSHELL_API_BASE") or DEFAULT_BASES.get(prov, "https://api.openai.com/v1")
        return OpenAICompatProvider(model=chosen_model, api_key=key, api_base=base, name=prov)

    raise ProviderError(
        f"Unsupported provider {prov!r}. Choose from: openai, openrouter, groq, ollama, openai-compat, gemini, anthropic."
    )
