---
status: active
updated: 2026-12-28
---

# MonoShell-harness

Minimalist, autonomous, single-tool coding agent harness built in Python, native to Windows, Linux, and macOS. Inspired by [microsoft/FreeHand](https://github.com/microsoft/FreeHand), adapted with a **secure-by-design** typed execution layer (`ShellPlan` + `CapabilityPolicy`) so the model has full autonomy inside the workspace without raw `shell=True` / `bash -c` exposure.

## Key info

- **Repository**: [karimgamin2000-beep/MonoShell-harness](https://github.com/karimgamin2000-beep/MonoShell-harness)
- **Package / CLI**: `monoshell-harness` (`monoshell` / `msh`)
- **Stack**: Python 3.10+, `rich`, `prompt_toolkit`, stdlib HTTP (`urllib.request`) for zero-bloat provider adapters
- **Providers (v1)**: OpenAI-compatible (OpenAI, OpenRouter, Groq, Ollama, LiteLLM), Google Gemini, Anthropic
- **Strategic role**: Personal fallback/backup agent harness in case main coding-agent providers or keys get cut off — minimalist rules + multi-provider fallback (including local Ollama) + future integration with an optimized Second Brain (BrainIA).
- **Scope v1**: Complete CLI core (agent loop, OpenCode-style TUI `MONOSHELL`, single typed `monoshell` tool, self-editable transcript memory, persistent sessions & `/rewind`, HTML export, turn meter, interactive & headless `-p` modes)
- **Scope v2 (planned)**: Local Web UI (`monoshell web`) and Desktop app
- **Hygiene & doc sync (`2026-12-28`)**: PR #2 merged (`a473279`, CI `test-and-docs` green) syncing `README.fr.md` with `README.md` (`-c` resume flag + `Développement & Tests` section; `ruff` clean, `52 passed`). Included in the weekly Antigravity automation `Weekly Hygiene — 3 Repos` (`weekly-repos-hygiene`, Mondays 9:00 AM `Africa/Abidjan`, created disabled).

## Decisions

- **2026-12-14 — Naming (`MonoShell-harness`)**: Chosen via `/brand-naming` to avoid PyPI/npm/GitHub collisions while keeping CLI commands short (`monoshell`, `msh`).
- **2026-12-14 — Secure-by-design single tool (`ShellPlan`)**: Instead of FreeHand's raw `bash -c` execution, `MonoShell-harness` exposes a single `monoshell` tool accepting a typed `ActionPlan` enforced by `CapabilityPolicy` and `ParseGapGuard` (`shell=False`, workspace-confined, sensitive-file blocking). *Rejected*: raw `subprocess(..., shell=True)` (violates security guardrails and fails on native Windows without WSL).
- **2026-12-14 — Zero-SDK HTTP adapters**: Built OpenAI-compatible, Gemini, and Anthropic adapters on Python stdlib (`urllib.request`) so installation stays fast and dependency-light. *Rejected*: bundling heavy provider SDKs in v1.
- **2026-12-14 — v1 CLI-first**: Focused v1 on a rock-solid, tested CLI and core loop before adding Web UI and Electron desktop in v2.
- **2026-12-16 — Personal fallback harness & Second Brain pairing**: Positioned `MonoShell-harness` as Karim's resilient backup harness (provider-agnostic, Ollama-ready, zero vendor lock-in) designed to pair cleanly with an optimized Second Brain (lightweight rules + BrainIA context).
