# Security Architecture: ShellPlan + CapabilityPolicy + ParseGapGuard

`MonoShell-harness` is **secure-by-design**: it gives an LLM a single `monoshell` tool without ever passing free-form shell strings to `bash -c`, `sh -c`, `powershell`, or `subprocess.run(..., shell=True)`.

---

## 1. Threat Model

Traditional coding agents often expose either:
- **Raw shell execution** (`bash -c "..."`), which is vulnerable to command injection, argument smuggling, and **ParseGap** bypasses (where a regex or AST validator interprets a command differently than the target shell).
- **Dozens of ad-hoc tools**, each with inconsistent path checks and environment leakage.

`MonoShell-harness` eliminates the shell interpreter from the execution path entirely.

---

## 2. Three-Layer Defense Pipeline

Every model tool call passes through three strict stages before touching the filesystem or OS:

```
LLM Tool Call (JSON)
       │
       ▼
┌─────────────────────────────────────────┐
│ 1. ShellPlan (ActionPlan / TypedAction) │  Strict schema parsing; rejects raw strings
└─────────────────────────────────────────┘
       │
       ▼
┌─────────────────────────────────────────┐
│ 2. CapabilityPolicy + ParseGapGuard     │  Workspace confinement, allowlists, vector checks
└─────────────────────────────────────────┘
       │
       ▼
┌─────────────────────────────────────────┐
│ 3. ShellPlanExecutor (shell=False)      │  Python pathlib builtins or direct argv spawn
└─────────────────────────────────────────┘
```

### Layer 1: Typed `ShellPlan` (`ActionPlan` & `TypedAction`)

Defined in `src/monoshell_harness/security/models.py`:
- The `monoshell` tool accepts an ordered `actions` list parsed into an `ActionPlan`.
- Only 8 typed `ActionType` variants exist:
  - **Builtins (no subprocess)**: `read_file`, `write_file`, `edit_file`, `list_dir`, `search_text`
  - **Git & Allowlisted Commands (`shell=False`)**: `git_status`, `git_diff`, `run_command`
- Bounds are validated at construction time (`start_line`/`end_line`, `max_entries` `1..2000`, `max_matches` `1..1000`, `timeout_seconds` `1..300`, `query` `1..256` chars).
- Any invalid or unrecognized action raises `PolicyViolationError` with a structured `vector` tag.

### Layer 2: `CapabilityPolicy` & `ParseGapGuard`

Defined in `src/monoshell_harness/security/policy.py`:

#### Workspace Confinement (`validate_path`)
- Rejects empty paths, control/null bytes (`[\x00-\x1f\x7f]`), absolute paths (`absolute_path_escape`), Windows drive-relative paths (e.g. `C:foo.py` via `PureWindowsPath`), backslash parent traversal (`..\`), and `..` segments (`path_traversal`).
- Resolves symlinks via `Path.resolve()` and verifies `resolved.relative_to(workspace_root)` (`symlink_escape`).
- Blocks sensitive files by default (`sensitive_path_access`):
  - `.env`, `.env.*`
  - `*.pem`, `*.key`
  - `*id_rsa*`, `*id_ed25519*`
  - `.git/config`, `.git/credentials`

#### Allowlisted Binaries (`DEFAULT_ALLOWED_PROGRAMS` & `allow_unconfined_commands`)
`run_command` is **disabled by default** (`DEFAULT_ALLOWED_PROGRAMS = frozenset()`) because general-purpose interpreters and VCS tools (`python`, `node`, `git`, `pytest`, `uv`, `npm`, `npx`, `pip`) can otherwise perform arbitrary filesystem I/O outside `workspace_root` or read denied files like `.env`.

- Host applications running inside an external OS/container sandbox can explicitly opt in by passing both `allowed_programs=...` and `allow_unconfined_commands=True` to `CapabilityPolicy`.
- Even when opted in, every `run_command` argument is checked against `ParseGapGuard`, parent traversal (`..`), absolute/drive-relative paths (`absolute_path_escape`), symlink escapes (`symlink_escape`), sensitive-file patterns (`sensitive_path_access`), and inline-execution/override flags (`python -c`, `node -e/--eval/-p/-r`, `git -C/-c/--git-dir/--work-tree/config`).
- `python` resolves to `sys.executable` and `pytest` resolves to `(sys.executable, "-m", "pytest", ...)` for reliable virtual-environment execution across Windows, macOS, and Linux.
- Flag injection is blocked in search queries and `git diff` paths (`_validate_flag_safe`).

#### `ParseGapGuard`
`ParseGapGuard` explicitly rejects raw shell strings (`reject_raw_shell`) and scans every `run_command` argument (`validate_arg`) for ParseGap bypass vectors:
- `command_substitution`: `$(` or backticks `` ` ``
- `ansi_c_quoting`: `$'...'`
- `process_substitution`: `<(` or `>(`
- `pipeline_or_chain`: `&&`, `||`, `|`, `;`
- `redirection`: `>>`, `<<`, `<<<`, `<`, `>`
- `newline_hiding`: `\r`, `\n`
- `brace_or_extglob`: `{a,b}` or extended globs `?(...)`, `*(...)`, `+(...)`, `@(...)`, `!(...)`
- `env_injection`: `LD_PRELOAD=`, `LD_LIBRARY_PATH=`, `BASH_ENV=`, `ENV=`, `IFS=`
- `dangerous_flag_exec`: `-exec`, `-execdir`, `-ok`, `--pre`, `--ext-diff`, `--upload-pack`, `-c core.`, `xargs`
- `shell_invocation`: `bash`, `sh`, `zsh`, `dash`, `powershell`, `pwsh`, `cmd`, `cmd.exe`
- `null_byte_injection` & `path_traversal` (`..` in arguments)

### Layer 3: `ShellPlanExecutor` (`shell=False`)

Defined in `src/monoshell_harness/security/executor.py`:
- **Pre-flight batch authorization**: `execute_plan()` calls `policy.authorize_and_compile()` on **every** action in the `ActionPlan` (tracking `pending_created_paths` across steps) before executing step 1.
- **Sanitized Environment**: `_build_sanitized_env()` forwards only safe OS keys (`PATH`, `SYSTEMROOT`, `COMSPEC`, `TEMP`, `TMP`, `HOME`, `USERPROFILE`, `LANG`, `LC_ALL`, `VIRTUAL_ENV`). Provider API keys (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, etc.) are never exposed to child processes.
- **Direct Execution**: file reads/writes/edits, directory listings, and text searches run purely in Python (`pathlib`), while `run_command`, `git_status`, and `git_diff` use `subprocess.run(..., shell=False, cwd=workspace_root, timeout=...)`.
- **Output Truncation & Audit Log**: `ShellPlanExecutor` enforces `MAX_OUTPUT_CHARS = 16000` per `stdout`/`stderr` stream (appending a clear truncation notice) so oversized outputs never blow up the LLM context window, and records every executed action in `executor.audit_log`.
