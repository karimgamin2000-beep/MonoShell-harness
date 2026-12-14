# Changelog

All notable changes to `MonoShell-harness` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Persistent configuration management (`~/.monoshell/config.json` and workspace `.monoshell/config.json`) with `monoshell config` / `--config` support.
- Named and ID-based session persistence under `.monoshell/sessions/<id>.json` with `--session`, `--list-sessions`, `/sessions`, and turn-level `/rewind <turn>` rollback.
- Self-contained HTML session export (`--export-html <path>` and `/export [path]`) with collapsible tool calls and meter summary.
- Model-aware pricing table and formatted context bar in `TurnMeter` (`/cost`).
- Safe output truncation in `ShellPlanExecutor` to prevent oversized `stdout`/`stderr` from exhausting LLM context.
- Automatic exponential-backoff retries on transient HTTP errors (`429`, `502`, `503`, `504`) in `providers/base.py` and `/providers` discovery helper.
- Comprehensive documentation suite under `docs/` (`usage.md`, `security.md`, `config.md`, `architecture.md`) plus `SECURITY.md`, `CONTRIBUTING.md`, and custom SVG header.

## [0.1.0] - 2026-04-01

### Added
- Initial release of `MonoShell-harness` (`monoshell` / `msh`).
- Single typed `monoshell` tool executing `ActionPlan` batches (`read_file`, `write_file`, `edit_file`, `list_dir`, `search_text`, `git_status`, `git_diff`, `run_command`) with `shell=False`.
- `CapabilityPolicy` and `ParseGapGuard` security engine for workspace confinement, sensitive-path blocking, allowlisted binaries, and sanitized subprocess environments.
- Self-editable transcript memory (`.monoshell/transcript.json`) with automatic on-disk edit detection.
- Transparent per-turn usage meter (`TurnMeter`).
- Zero-SDK HTTP adapters for OpenAI, OpenRouter, Groq, Ollama, OpenAI-compatible endpoints, Google Gemini, and Anthropic.
- Interactive REPL (`prompt_toolkit` + `rich`) and headless `-p` CLI mode.
