# Roadmap — MonoShell-harness

## v1 — Core CLI & Secure Autonomous Harness
- [x] Project scoping & naming (`MonoShell-harness`)
- [x] Typed `ShellPlan` security engine (`CapabilityPolicy`, `ParseGapGuard`, `ShellPlanExecutor`)
- [x] Multi-provider adapters (OpenAI-compatible, Gemini, Anthropic)
- [x] Self-editable `TranscriptMemory` & `TurnMeter` (context size, tokens, cost, elapsed time)
- [x] Minimalist `prompt.md` (~180 words) & `MonoShellHarness` agent loop
- [x] Interactive & headless (`-p`) CLI (`monoshell` / `msh`)
- [x] Full unit & integration test suite (`pytest`)
- [x] Public GitHub `README.md`, MIT `LICENSE`, and CI workflow

## v2 — Web UI & Desktop (Planned)
- [ ] Local Web UI (`monoshell web`) with live streaming & transcript inspector
- [ ] Desktop wrapper (Electron / Tauri) sharing session state with CLI
