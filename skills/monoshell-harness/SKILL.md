---
name: monoshell-harness
description: "Run and integrate MonoShell-harness, a minimalist, secure-by-design single-tool coding agent harness (ShellPlan + multi-provider CLI). Use when running autonomous headless coding tasks, switching to a fallback agent harness, or configuring ShellPlan-confined execution."
license: MIT
---

# MonoShell-harness

Minimalist, secure-by-design single-tool coding agent harness (`monoshell` / `msh`) for Windows, macOS, and Linux.

## When to Invoke

- Running an autonomous coding task with a single typed `monoshell` tool (`shell=False`, workspace-confined via `CapabilityPolicy` and `ParseGapGuard`).
- Using `MonoShell-harness` as a resilient multi-provider fallback harness (OpenAI, OpenRouter, Groq, Ollama, Gemini, Anthropic).
- Exporting auditable HTML session transcripts or rewinding turns (`/rewind`).

## Quick Usage

1. **Run directly via `npx` (no global install needed):**
   ```bash
   npx github:karimgamin2000-beep/MonoShell-harness
   npx github:karimgamin2000-beep/MonoShell-harness -p "Summarize this repository and run tests"
   ```
2. **Or install globally via `uv`:**
   ```bash
   uv tool install git+https://github.com/karimgamin2000-beep/MonoShell-harness
   monoshell
   ```
3. **Configure a provider & model:**
   ```bash
   monoshell config --provider gemini --model gemini-2.5-flash --scope user
   # Or use local Ollama with zero API keys:
   monoshell --provider ollama --model qwen2.5-coder:14b
   ```
4. **Interactive TUI commands:**
   - `/new`, `/theme`, `/sessions`, `/rewind <turn>`, `/export [path]`, `/cost`, `/model <name>`, `/provider <name>`, `/config`, `/exit`.
