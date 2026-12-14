"""Factory for instantiating LLM providers from CLI flags or environment variables."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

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


SUPPORTED_PROVIDERS: tuple[str, ...] = (
    "openai",
    "openrouter",
    "groq",
    "ollama",
    "openai-compat",
    "gemini",
    "anthropic",
)


def list_supported_providers() -> list[str]:
    """Return the list of supported LLM provider identifiers."""
    return list(SUPPORTED_PROVIDERS)


def load_provider_config(config_path: Path | str | None = None) -> dict[str, Any]:
    """Load provider defaults from a JSON config file or MONOSHELL_CONFIG env var."""
    raw_path = config_path or os.environ.get("MONOSHELL_CONFIG")
    if not raw_path:
        return {}
    path = Path(raw_path).expanduser()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProviderError(f"Invalid provider config at {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ProviderError(f"Provider config at {path} must be a JSON object")
    return data


def create_provider(
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    api_base: str | None = None,
    config: Mapping[str, Any] | None = None,
) -> LLMProvider:
    """Create an LLMProvider from explicit args, environment variables, or config defaults."""
    cfg: Mapping[str, Any] = config if config is not None else load_provider_config()
    prov = str(provider or os.environ.get("MONOSHELL_PROVIDER") or cfg.get("provider") or "openai").lower().strip()

    providers_section = cfg.get("providers")
    prov_cfg: Mapping[str, Any] = (
        providers_section.get(prov, {})
        if isinstance(providers_section, Mapping) and isinstance(providers_section.get(prov), Mapping)
        else {}
    )

    chosen_model = str(
        model
        or os.environ.get("MONOSHELL_MODEL")
        or prov_cfg.get("model")
        or cfg.get("model")
        or DEFAULT_MODELS.get(prov, "gpt-4.1")
    )
    cfg_key = str(prov_cfg.get("api_key") or cfg.get("api_key") or "")
    cfg_base = prov_cfg.get("api_base") or cfg.get("api_base")

    if prov == "gemini":
        key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or cfg_key
        base = api_base or os.environ.get("MONOSHELL_API_BASE") or (str(cfg_base) if cfg_base else None)
        if base:
            return GeminiProvider(model=chosen_model, api_key=key, api_base=base)
        return GeminiProvider(model=chosen_model, api_key=key)

    if prov == "anthropic":
        key = api_key or os.environ.get("ANTHROPIC_API_KEY") or cfg_key
        base = api_base or os.environ.get("MONOSHELL_API_BASE") or (str(cfg_base) if cfg_base else None)
        if base:
            return AnthropicProvider(model=chosen_model, api_key=key, api_base=base)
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
        key = api_key or (os.environ.get(env_var, "") if env_var else "") or cfg_key
        base = str(
            api_base
            or os.environ.get("MONOSHELL_API_BASE")
            or cfg_base
            or DEFAULT_BASES.get(prov, "https://api.openai.com/v1")
        )
        return OpenAICompatProvider(model=chosen_model, api_key=key, api_base=base, name=prov)

    supported = ", ".join(SUPPORTED_PROVIDERS)
    raise ProviderError(f"Unsupported provider {prov!r}. Choose from: {supported}.")
