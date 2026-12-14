# Usage Guide

`MonoShell-harness` (`monoshell` / `msh`) runs in both **interactive REPL** mode and **headless** (`-p`) mode across Windows, macOS, and Linux.

---

## Interactive Mode

Start an interactive session in the current workspace:

```bash
uv run monoshell
# or using the short alias:
uv run msh
```

### Interactive Slash Commands

| Command | Description |
| --- | --- |
| `/help` | Show available slash commands. |
| `/sessions` | List saved sessions in `.monoshell/sessions/`. |
| `/sessions <id>` | Switch to and load a specific session (supports `latest`). |
| `/rewind <turn>` | Roll back conversation (and tracked file snapshots) to `<turn>`. |
| `/export [path]` | Export the current session to a self-contained HTML report. |
| `/cost` | Display detailed token usage, estimated cost, and context bar. |
| `/meter` | Print the compact one-line turn meter. |
| `/config` | Show the effective configuration for the current workspace. |
| `/providers` | List all supported LLM providers and their default models. |
| `/provider <name>` | Switch provider mid-session (e.g. `/provider gemini`). |
| `/model <name>` | Switch model mid-session (e.g. `/model gpt-4.1-mini`). |
| `/clear` | Clear the current session transcript. |
| `/exit`, `/quit` | Exit the interactive REPL. |

---

## Headless Mode (`-p`)

Run a single task non-interactively and print the final answer to `stdout`:

```bash
uv run monoshell -p "Add unit tests for utils.py and run pytest"
```

Combine `-p` with `--export-html` to save a shareable HTML trace of the run:

```bash
uv run monoshell -p "Refactor parser.py" --export-html report.html
```

---

## Session Management & Rewind

Sessions are persisted under `.monoshell/sessions/<id>.json` with a `latest` pointer:

```bash
# Resume the latest session
uv run monoshell -c
uv run monoshell --session latest

# Start or resume a named/ID session
uv run monoshell --session auth-refactor

# List all saved sessions in the workspace
uv run monoshell --list-sessions

# Export an existing session directly to HTML
uv run monoshell --session auth-refactor --export-html auth-report.html
```

Inside the REPL, `/rewind <turn>` restores the conversation history (and tracked file snapshots) back to the specified turn index.

---

## Configuration Subcommand

Configure defaults per workspace or globally for your user profile:

```bash
# Show effective configuration
uv run monoshell --config
uv run monoshell config --show

# Save workspace defaults (.monoshell/config.json)
uv run monoshell config --provider openrouter --model openai/gpt-4.1 --max-turns 30 --scope workspace

# Save global user defaults (~/.monoshell/config.json)
uv run monoshell config --provider gemini --model gemini-2.5-flash --scope user
```

---

## CLI Options Reference

| Flag | Description |
| --- | --- |
| `-p`, `--prompt <text>` | Run a single task headlessly and print the final answer. |
| `-c`, `--continue` | Resume the previous session transcript. |
| `--session <id>` | Load or create a named/ID session (supports `latest`). |
| `--list-sessions` | List all saved sessions in the workspace and exit. |
| `--export-html <path>` | Export the active or loaded session to a self-contained HTML file. |
| `--config` | Print effective configuration and exit. |
| `--provider <name>` | Provider (`openai`, `openrouter`, `groq`, `ollama`, `openai-compat`, `gemini`, `anthropic`). |
| `--model <name>` | Override the model name. |
| `--api-base <url>` | Custom OpenAI-compatible base URL. |
| `--workspace <dir>` | Workspace root directory (default: `.`). |
| `--max-turns <n>` | Maximum autonomous turns per task (default: `25`). |
| `--version` | Show version and exit. |
