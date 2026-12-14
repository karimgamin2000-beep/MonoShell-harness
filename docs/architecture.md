# Architecture Overview

`MonoShell-harness` is designed around **minimalist autonomy** paired with **secure-by-design execution**. Instead of wrapping an LLM in dozens of overlapping tools and rigid orchestration graphs, it provides a single, transparent loop over one typed tool.

---

## High-Level System Diagram

```
User (Interactive REPL / Headless -p)
        │
        ▼
┌───────────────────────────────────────────────────────────┐
│ CLI (cli.py)                                              │
│  • Argparse + Rich / prompt_toolkit REPL                  │
│  • Slash commands (/help, /sessions, /rewind, /export...) │
└───────────────────────────────────────────────────────────┘
        │
        ▼
┌───────────────────────────────────────────────────────────┐
│ Core Agent Loop (harness.py)                              │
│  • ~180-word descriptive system prompt (prompt.md)        │
│  • Syncs self-editable transcript (memory.py)             │
│  • Records tokens, cost, context bar (meter.py)           │
│  • Manages named sessions & HTML export                   │
└───────────────────────────────────────────────────────────┘
        │                                    │
        ▼                                    ▼
┌───────────────────────────┐    ┌──────────────────────────┐
│ LLM Providers (providers/)│    │ Security Engine          │
│  • Zero-SDK stdlib HTTP   │    │  • ActionPlan (models.py)│
│  • Exponential backoff    │    │  • CapabilityPolicy        │
│  • OpenAI / OpenRouter    │    │  • ParseGapGuard         │
│  • Groq / Ollama / Compat │    │  • ShellPlanExecutor     │
│  • Gemini / Anthropic     │    │    (shell=False)         │
└───────────────────────────┘    └──────────────────────────┘
```

---

## Core Modules

### 1. `harness.py` — The Minimal Loop
`MonoShellHarness` runs a straightforward turn loop up to `max_turns`:
1. Syncs `messages` from disk if the model edited `.monoshell/transcript.json`.
2. Sends `(system_prompt, messages)` to the configured `LLMProvider`.
3. Records token and cost metrics in `TurnMeter`.
4. If the model returns a `ToolCall` for `monoshell`, parses it into an `ActionPlan`, authorizes every step pre-flight, executes with `shell=False`, and appends the compact results.
5. Repeats until the model replies without a tool call (or hits `max_turns`).

### 2. `security/` — Typed `ShellPlan` Execution
- `models.py`: Defines `ActionPlan`, `TypedAction` (`read_file`, `write_file`, `edit_file`, `list_dir`, `search_text`, `git_status`, `git_diff`, `run_command`), `ExecutionResult`, and `PolicyViolationError`.
- `policy.py`: Implements `CapabilityPolicy` (workspace confinement, sensitive-file blocklist, allowlisted binaries) and `ParseGapGuard` (explicitly blocks raw shell strings and injection vectors).
- `executor.py`: Implements `ShellPlanExecutor`, executing file/search actions via Python `pathlib` builtins and allowlisted commands via `subprocess.run(..., shell=False)` with a sanitized environment and safe output truncation.

### 3. `memory.py` & `session.py` — Self-Editable Context & Sessions
- **Self-editable transcript** (`.monoshell/transcript.json`): Persisted after every turn. The model can inspect, prune, or summarize its own transcript using `read_file` / `edit_file` / `write_file`; `TranscriptMemory.sync_from_disk_if_edited()` automatically reloads the edited version on the next turn.
- **Named sessions** (`.monoshell/sessions/<id>.json`): Enables switching between workspaces/tasks, resuming sessions (`-c` / `--session`), and turn-level rewinding (`/rewind <turn>`).
- **Optional auto-compaction**: Disabled by default (`auto_compact_threshold = None`) to preserve model-managed context, but configurable when desired.

### 4. `meter.py` — Transparent Per-Turn Meter
Tracks turns, input/output/cached tokens, approximate context utilization, model-aware estimated cost (`MODEL_PRICING` across OpenAI, Gemini, Anthropic, OpenRouter, Groq, Ollama), and elapsed wall time.

### 5. `providers/` — Zero-SDK Multi-Provider Adapters
Built purely on Python's standard library (`urllib.request` + `json`) with automatic exponential-backoff retries on transient HTTP errors (`429`, `502`, `503`, `504`):
- `openai_compat.py` (OpenAI, OpenRouter, Groq, Ollama, LiteLLM / custom `api_base`)
- `gemini.py` (Google Gemini)
- `anthropic.py` (Anthropic Claude)

### 6. `export.py` — Self-Contained HTML Export
Exports any session transcript into a clean, standalone HTML report with collapsible tool calls, syntax-readable blocks, and a session meter summary.
