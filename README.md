# MonoShell-harness

A minimalist, **secure-by-design** single-tool coding agent harness for Windows, Linux, and macOS.

## What the Project Is

`MonoShell-harness` (`monoshell` / `msh`) gives a frontier LLM one minimal loop, a ~180-word descriptive system prompt, self-editable transcript memory, a transparent per-turn usage meter, and a **single typed `monoshell` tool** — without bloated multi-tool schemas, rigid workflows, or raw `shell=True` execution.

> Inspired by the minimalist harness philosophy of [microsoft/FreeHand](https://github.com/microsoft/FreeHand), reimagined as a cross-platform, Windows-native, security-first implementation.

## Why It Exists

Traditional coding agent harnesses ship dozens of overlapping tools, heavy system prompts, and fixed compaction thresholds. At the same time, passing raw `bash -c` strings from an LLM straight to the OS exposes local machines to command injection and ParseGap bypasses.

`MonoShell-harness` solves both problems:
1. **Minimalist autonomy**: one loop, one tool, model-managed context.
2. **Secure-by-design execution**: every action is a typed `ShellPlan` (`ActionPlan`) validated by `CapabilityPolicy` and `ParseGapGuard` before running with `shell=False`, confined strictly inside the workspace.

## Key Features

- **Single Typed Tool (`monoshell`)**: executes ordered `ActionPlan` batches (`read_file`, `write_file`, `edit_file`, `list_dir`, `search_text`, `git_status`, `git_diff`, `run_command`) with `shell=False` and a sanitized environment.
- **Self-Editable Context Memory**: conversation state is persisted to `.monoshell/transcript.json`. The model can read, prune, or reorganize its own transcript; on-disk edits are automatically reloaded on the next turn.
- **Transparent Turn Meter**: appends turn count, approximate context tokens, input/output/cached tokens, estimated cost, and elapsed time after every turn.
- **Zero-SDK Multi-Provider Support**: built on Python stdlib HTTP for fast installs across **OpenAI**, **OpenRouter**, **Groq**, **Ollama**, **LiteLLM** (`openai-compat`), **Google Gemini**, and **Anthropic**.
- **Cross-Platform CLI**: works natively on Windows, macOS, and Linux in both interactive (`monoshell`) and headless (`monoshell -p "..."`) modes.

## Challenges Faced & How They Were Overcome

- **Balancing "one tool" simplicity with OS safety**: Instead of exposing 15+ separate tools or allowing raw `bash -c`, `MonoShell-harness` uses a single `monoshell` tool backed by a typed `ActionPlan` schema and pre-flight `CapabilityPolicy` authorization (`..` traversal blocking, `.env`/`*.key` protection, allowlisted dev binaries, and `ParseGapGuard` checks).
- **Native Windows compatibility**: Replaced POSIX-only shell assumptions with Python `pathlib` builtins for file/search operations and `sys.executable` resolution for `python`/`pytest` commands.

## Installation & Usage

Requires **Python 3.10+**.

```bash
git clone https://github.com/karimgamin2000-beep/MonoShell-harness.git
cd MonoShell-harness
uv sync --extra dev
```

### Quick Start

```bash
# Set your provider API key (e.g., OpenAI, OpenRouter, Gemini, or Anthropic)
export OPENAI_API_KEY="sk-..."

# Interactive mode
uv run monoshell

# Headless mode
uv run monoshell -p "Add unit tests for utils.py and run pytest"

# Resume previous session
uv run monoshell -c

# Use Gemini or OpenRouter
GEMINI_API_KEY="..." uv run monoshell --provider gemini --model gemini-2.5-flash
OPENROUTER_API_KEY="..." uv run monoshell --provider openrouter --model openai/gpt-4.1
```

## Development & Tests

```bash
uv run pytest -v
uv run ruff check src tests
```

## Roadmap

- **v1 (Current)**: Complete CLI core, `ShellPlan` security engine, multi-provider adapters, self-editable memory, and turn meter.
- **v2 (Planned)**: Local Web UI (`monoshell web`) and Desktop companion app.

## License

MIT — see [LICENSE](LICENSE).
