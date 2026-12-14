# Configuration Guide

`MonoShell-harness` supports layered JSON configuration so you can set personal defaults globally while overriding settings per project workspace.

---

## Configuration Precedence

Settings are resolved in the following order (later sources override earlier ones):

1. **Built-in defaults** (`max_turns = 25`, `auto_compact_threshold = None`)
2. **User config**: `~/.monoshell/config.json`
3. **Workspace config**: `<workspace>/.monoshell/config.json`
4. **Environment variables** (`MONOSHELL_PROVIDER`, `MONOSHELL_MODEL`, `MONOSHELL_API_BASE`, and provider API keys)
5. **CLI flags** (`--provider`, `--model`, `--api-base`, `--max-turns`, etc.)

---

## Config Schema (`config.json`)

Both `~/.monoshell/config.json` and `<workspace>/.monoshell/config.json` use the same JSON schema:

```json
{
  "provider": "openai",
  "model": "gpt-4.1",
  "api_base": null,
  "max_turns": 25,
  "auto_compact_threshold": null
}
```

### Keys

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `provider` | `string \| null` | `null` (`"openai"` at runtime) | Default provider (`openai`, `openrouter`, `groq`, `ollama`, `openai-compat`, `gemini`, `anthropic`). |
| `model` | `string \| null` | `null` (provider default) | Default model identifier for the chosen provider. |
| `api_base` | `string \| null` | `null` | Custom OpenAI-compatible base URL (e.g. LiteLLM, vLLM, or local proxy). |
| `max_turns` | `integer` | `25` | Maximum autonomous agent loop turns per task. |
| `auto_compact_threshold` | `integer \| null` | `null` (disabled) | Optional character threshold for automatic context compaction. Disabled by default to preserve model-managed memory. |

---

## Environment Variables

API keys are **never** stored in `config.json`. Set them via environment variables:

| Provider | Environment Variable(s) | Default Model |
| --- | --- | --- |
| `openai` | `OPENAI_API_KEY` | `gpt-4.1` |
| `openrouter` | `OPENROUTER_API_KEY` | `openai/gpt-4.1` |
| `groq` | `GROQ_API_KEY` | `llama-3.3-70b-versatile` |
| `ollama` | *(none required)* | `qwen2.5-coder:14b` |
| `openai-compat` | `OPENAI_API_KEY` | `gpt-4.1` |
| `gemini` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `gemini-2.5-flash` |
| `anthropic` | `ANTHROPIC_API_KEY` | `claude-sonnet-4-20250514` |

You can also override provider, model, and base URL via:
- `MONOSHELL_PROVIDER`
- `MONOSHELL_MODEL`
- `MONOSHELL_API_BASE`

---

## Managing Config from the CLI

View or initialize configuration from the command line or interactive REPL:

```bash
# Inspect effective configuration
monoshell --config
monoshell config --show

# Save workspace or user defaults
monoshell config --provider openrouter --model openai/gpt-4.1 --max-turns 30 --scope workspace
monoshell config --provider gemini --model gemini-2.5-flash --scope user

# Override for a single run
monoshell --provider gemini --model gemini-2.5-flash --max-turns 15
```

Inside an interactive session, use `/config` to inspect the active configuration, `/provider <name>` to switch providers, and `/model <name>` to switch models.
