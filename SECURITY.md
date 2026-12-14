# Security Policy

`MonoShell-harness` is built around a **secure-by-design** execution model (`ShellPlan` + `CapabilityPolicy` + `ParseGapGuard`). Security reports and hardening suggestions are welcome.

## Supported Versions

| Version | Supported |
| ------- | --------- |
| `0.1.x` | Yes       |

## Threat Model & Guarantees

`MonoShell-harness` enforces:
- **Zero raw shell execution**: all model actions must parse into typed `ActionPlan` / `TypedAction` models and execute with `shell=False`.
- **Workspace confinement**: paths are resolved against `workspace_root`; absolute paths, `..` traversal, symlink escapes, and control/null bytes are rejected.
- **Sensitive path protection**: `.env`, `.env.*`, `*.pem`, `*.key`, `*id_rsa*`, `*id_ed25519*`, `.git/config`, and `.git/credentials` are blocked by default.
- **ParseGap defense**: `ParseGapGuard` rejects command substitution, pipelines/chaining, redirections, ANSI-C quoting, env overrides, and nested shell invocations in command arguments.
- **Sanitized subprocess environment**: `ShellPlanExecutor` strips API keys and dynamic linker variables before spawning allowlisted binaries.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities, ParseGap bypasses, or workspace escape bugs.

Instead, report vulnerabilities privately:
1. Open a **GitHub Security Advisory** (Private Vulnerability Reporting) on the repository:
   `https://github.com/karimgamin2000-beep/MonoShell-harness/security/advisories/new`
2. Include:
   - A clear description of the vulnerability and affected module(s).
   - Minimal reproduction steps or a failing `pytest` case.
   - Expected vs. actual `CapabilityPolicy` / `ParseGapGuard` behavior.

You can expect an acknowledgment within **72 hours** and a remediation plan or patch once reproduced.
