# Contributing to MonoShell-harness

Thank you for your interest in contributing to `MonoShell-harness`!

## Philosophy

`MonoShell-harness` follows two core principles:
1. **Minimalist harness**: one minimal loop, one typed `monoshell` tool, model-managed context memory, and transparent per-turn metering. Avoid adding overlapping tools or rigid orchestration workflows.
2. **Secure-by-design execution**: never introduce `shell=True`, raw `bash -c` / `sh -c` execution, or unvalidated path/argument handling. All new actions or capabilities must go through `TypedAction`, `CapabilityPolicy`, `ParseGapGuard`, and `ShellPlanExecutor`.

## Development Setup

Requires **Python 3.10+** and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/karimgamin2000-beep/MonoShell-harness.git
cd MonoShell-harness
uv sync --extra dev
```

## Running Tests & Linting

Before opening a pull request, ensure all tests and lint checks pass:

```bash
uv run pytest -v
uv run ruff check src tests
```

## Project Layout

- `src/monoshell_harness/harness.py` — core agent loop & `HarnessConfig`
- `src/monoshell_harness/cli.py` — interactive & headless CLI (`monoshell` / `msh`)
- `src/monoshell_harness/memory.py` — self-editable `.monoshell/transcript.json` persistence
- `src/monoshell_harness/meter.py` — token, context, cost, and latency meter
- `src/monoshell_harness/security/` — `ShellPlan` models, `CapabilityPolicy`, `ParseGapGuard`, `ShellPlanExecutor`
- `src/monoshell_harness/providers/` — zero-SDK HTTP adapters (`openai`, `openrouter`, `groq`, `ollama`, `openai-compat`, `gemini`, `anthropic`)
- `tests/` — unit and integration test suite
- `docs/` — architecture, security, configuration, and usage guides

## Pull Request Checklist

- Keep changes focused and backwards-compatible where possible.
- Add or update unit tests in `tests/` for any new behavior or security rule.
- Update relevant documentation in `docs/` or `README.md` if CLI flags, config keys, or security policies change.
- Verify `uv run pytest -v` and `uv run ruff check src tests` pass with zero errors.
