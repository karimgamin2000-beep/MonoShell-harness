<div align="center">
  <img src="docs/assets/readme-header.png" alt="MonoShell-harness" width="680" />

  <p>
    <b>English</b> · <a href="README.fr.md">Français</a>
  </p>

  <p>
    <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-10b981?style=flat-square" alt="License: MIT" /></a>
    <a href="docs/security.md"><img src="https://img.shields.io/badge/execution-shell%3DFalse-22d3ee?style=flat-square" alt="shell=False" /></a>
    <a href="docs/security.md"><img src="https://img.shields.io/badge/security-ShellPlan%20%2B%20ParseGapGuard-0ea5e9?style=flat-square" alt="ShellPlan + ParseGapGuard" /></a>
    <a href="docs/usage.md"><img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-64748b?style=flat-square" alt="Cross-Platform" /></a>
  </p>

  <p>
    <strong>A minimalist, secure-by-design single-tool coding agent harness.</strong><br />
    One loop. One typed <code>monoshell</code> tool. Zero <code>shell=True</code>.
  </p>
</div>

---

## What Is MonoShell-harness?

`MonoShell-harness` (`monoshell` / `msh`) is an AI agent harness where you work with an autonomous coding agent just like FreeHand — built around a clean, OpenCode-inspired terminal UI and a **zero-shell security boundary**.

An AI agent is software capable of interacting with its environment and taking actions to achieve a defined goal. Its operation relies on a language model running in a real-time loop, with controlled access to tools, external services, and structured memory.

## Why MonoShell-harness?

Most coding agent harnesses either ship **dozens of overlapping tools** with heavy system prompts, or pass **raw `bash -c` strings** straight to an OS shell — exposing local machines to command injection, path traversal, and ParseGap bypasses.

`MonoShell-harness` (`monoshell` / `msh`) pairs **minimalist model autonomy** with **zero-shell typed execution**:

| Capability | Typical Agent Harness | `microsoft/FreeHand` | `MonoShell-harness` |
| --- | --- | --- | --- |
| **Tool Surface** | 15–30 overlapping tools | 1 raw `bash` tool | **1 typed `monoshell` tool** (`ActionPlan`) |
| **Shell Execution** | `shell=True` / `bash -c` | `bash` subprocess | **`shell=False` only** (`ShellPlanExecutor`) |
| **Security Boundary** | Prompt instructions / ad-hoc regex | OS user permissions | **`CapabilityPolicy` + `ParseGapGuard`** |
| **Windows Native** | Often POSIX / WSL assumed | POSIX-first | **Native Windows, macOS & Linux** |
| **Context Memory** | Hidden opaque compaction | Self-editable transcript | **Self-editable transcript + optional compaction** |
| **Sessions & Rewind** | Linear or none | File-based | **Named sessions + turn-level `/rewind` + HTML export** |
| **Provider SDKs** | Heavy vendor SDKs | OpenAI / vendor-specific | **Zero-SDK stdlib HTTP** (7 providers + retries) |

> *Inspired by the minimalist harness philosophy of [microsoft/FreeHand](https://github.com/microsoft/FreeHand), reimagined as a cross-platform, Windows-native, security-first implementation.*

---

## Architecture Overview

```
User (Interactive REPL / Headless -p)
        │
        ▼
  cli.py (Rich + prompt_toolkit, slash commands, sessions, HTML export)
        │
        ▼
  harness.py (~180-word prompt.md, memory.py sync, model-aware meter.py)
        │
        ├──▶ providers/ (Zero-SDK HTTP + exponential backoff: OpenAI, OpenRouter,
        │                Groq, Ollama, OpenAI-compat, Gemini, Anthropic)
        │
        └──▶ security/  (ActionPlan -> CapabilityPolicy + ParseGapGuard -> ShellPlanExecutor)
                         • Builtins (pathlib): read_file, write_file, edit_file, list_dir, search_text
                         • Subprocess (shell=False, sanitized env): git_status, git_diff, run_command
```

See [docs/architecture.md](docs/architecture.md) and [docs/security.md](docs/security.md) for the full design.

---

## Quickstart

Requires **Node.js 18+** (or **Python 3.10+** / [uv](https://docs.astral.sh/uv/)).

### Install the agent skill (`skills.sh`) or run directly with `npx`

**Install the skill into your AI coding agent (Antigravity, Claude Code, Codex, Cursor):**

```bash
npx skills add karimgamin2000-beep/MonoShell-harness
```

**Run the CLI directly with `npx` (no permanent install):**

```bash
npx github:karimgamin2000-beep/MonoShell-harness
```

Pass any flag directly (e.g. headless mode or custom provider):

```bash
npx github:karimgamin2000-beep/MonoShell-harness -p "Summarize this repository"
```

### Or install globally (`monoshell` / `msh`)

**Via `uv` / `pip`:**

```bash
uv tool install git+https://github.com/karimgamin2000-beep/MonoShell-harness
# or: pip install git+https://github.com/karimgamin2000-beep/MonoShell-harness
```

**Or one-line installer:**

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/karimgamin2000-beep/MonoShell-harness/main/install.sh | sh
```

```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/karimgamin2000-beep/MonoShell-harness/main/install.ps1 | iex
```

<details>
<summary>Development install (from source)</summary>

```bash
git clone https://github.com/karimgamin2000-beep/MonoShell-harness.git
cd MonoShell-harness
uv sync --extra dev
```

</details>

### Interactive & Headless

```bash
export OPENAI_API_KEY="sk-..."

# Interactive REPL
uv run monoshell

# Headless single-task mode
uv run monoshell -p "Add unit tests for utils.py and run pytest"
```

### Sessions, Rewind & HTML Export

```bash
# Start or resume a named session
uv run monoshell --session auth-refactor

# Resume the latest session
uv run monoshell -c

# List all saved sessions
uv run monoshell --list-sessions

# Export a session to a self-contained HTML report
uv run monoshell --session auth-refactor --export-html report.html
```

Inside the REPL, use `/sessions`, `/rewind <turn>`, `/export [path]`, `/cost`, `/config`, and `/providers`.

### Providers & Configuration

Zero-SDK adapters work out of the box with **OpenAI**, **OpenRouter**, **Groq**, **Ollama**, **OpenAI-compatible** (`LiteLLM` / `vLLM`), **Google Gemini**, and **Anthropic**:

```bash
# Gemini
GEMINI_API_KEY="..." uv run monoshell --provider gemini --model gemini-2.5-flash

# OpenRouter
OPENROUTER_API_KEY="..." uv run monoshell --provider openrouter --model openai/gpt-4.1

# Local Ollama (no API key needed)
uv run monoshell --provider ollama --model qwen2.5-coder:14b

# Save workspace or user defaults
uv run monoshell config --provider openrouter --model openai/gpt-4.1 --scope workspace
```

---

## Documentation

- [Usage Guide](docs/usage.md) — Interactive REPL, slash commands, headless mode, sessions, and CLI flags
- [Security Architecture](docs/security.md) — `ShellPlan`, `CapabilityPolicy`, `ParseGapGuard`, and `ShellPlanExecutor`
- [Configuration Guide](docs/config.md) — Layered `config.json`, precedence, and environment variables
- [Architecture Overview](docs/architecture.md) — Module layout and core agent loop
- [Security Policy](SECURITY.md) — Threat model and vulnerability reporting
- [Contributing](CONTRIBUTING.md) — Development setup, tests, and PR guidelines
- [Changelog](CHANGELOG.md) — Release history

---

## Development & Tests

```bash
uv run pytest -v
uv run ruff check src tests
```

## License

MIT — see [LICENSE](LICENSE).
