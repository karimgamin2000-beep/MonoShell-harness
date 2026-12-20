"""Positive capability policy and ParseGap defense for MonoShell-harness."""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

from .models import (
    ActionType,
    EditFileAction,
    GitDiffAction,
    GitStatusAction,
    ListDirAction,
    PolicyViolationError,
    ReadFileAction,
    RunCommandAction,
    SearchTextAction,
    TypedAction,
    WriteFileAction,
)

_CONTROL_OR_NULL_RE = re.compile(r"[\x00-\x1f\x7f]")

_PARSEGAP_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("command_substitution", re.compile(r"\$\(|`")),
    ("ansi_c_quoting", re.compile(r"\$'[^']*'")),
    ("process_substitution", re.compile(r"<\(|>\(")),
    ("pipeline_or_chain", re.compile(r"&&|\|\||[|;]")),
    ("redirection", re.compile(r"(?:>>|<<|<<<|[<>])")),
    ("newline_hiding", re.compile(r"[\r\n]")),
    ("brace_or_extglob", re.compile(r"\{[^}]*,[^}]*\}|[?*+@!]\(")),
    ("env_injection", re.compile(r"\b(?:LD_PRELOAD|LD_LIBRARY_PATH|BASH_ENV|ENV|IFS)=")),
    ("dangerous_flag_exec", re.compile(r"(?:^|\s)(?:-exec|-execdir|-ok|--pre|--ext-diff|--upload-pack|-c\s+core\.|xargs\b)")),
    ("shell_invocation", re.compile(r"\b(?:bash|sh|zsh|dash|powershell|pwsh|cmd(?:\.exe)?)\b")),
)

# Secure-by-default: no external programs/interpreters are allowed in RunCommandAction
# unless explicitly opted into by the host application.
DEFAULT_ALLOWED_PROGRAMS: frozenset[str] = frozenset()

# Interpreters, package managers, and VCS binaries capable of arbitrary file I/O
# outside workspace_root or reading denied files (e.g. .env) unless externally sandboxed.
UNCONFINED_INTERPRETER_PROGRAMS: frozenset[str] = frozenset({
    "python",
    "python3",
    "pytest",
    "uv",
    "git",
    "node",
    "npm",
    "npx",
    "pip",
    "pip3",
})


class ParseGapGuard:
    """Explicitly rejects raw shell strings and classifies ParseGap bypass attempts."""

    @staticmethod
    def reject_raw_shell(raw_command: str) -> None:
        if not isinstance(raw_command, str):
            raise PolicyViolationError("Raw command must be a string", vector="invalid_type")
        for vector_name, pattern in _PARSEGAP_PATTERNS:
            if pattern.search(raw_command):
                raise PolicyViolationError(
                    f"Free-form shell execution is disabled (detected ParseGap vector: {vector_name}). "
                    "Use a typed ShellPlan ActionPlan instead.",
                    vector=vector_name,
                )
        raise PolicyViolationError(
            "Free-form shell execution is disabled. Use a typed ShellPlan ActionPlan instead.",
            vector="raw_shell_forbidden",
        )

    @staticmethod
    def validate_arg(arg: str) -> None:
        if not isinstance(arg, str):
            raise PolicyViolationError("Command argument must be a string", vector="invalid_arg")
        if _CONTROL_OR_NULL_RE.search(arg):
            raise PolicyViolationError("Control or null byte in argument", vector="null_byte_injection")
        for vector_name, pattern in _PARSEGAP_PATTERNS:
            if pattern.search(arg):
                raise PolicyViolationError(
                    f"Disallowed ParseGap pattern in argument ({vector_name}): {arg!r}",
                    vector=vector_name,
                )


class CapabilityPolicy:
    """Positive capability specification for validating and compiling TypedActions."""

    DEFAULT_DENIED_PATTERNS: tuple[str, ...] = (
        ".env",
        ".env.*",
        "*.pem",
        "*.key",
        "*id_rsa*",
        "*id_ed25519*",
        ".git",
        ".git/*",
        ".git/**",
        ".monoshell/sessions",
        ".monoshell/sessions/*",
        ".monoshell/sessions/**",
        ".monoshell/config.json",
    )

    def __init__(
        self,
        workspace_root: Path | str,
        allowed_actions: frozenset[ActionType] | None = None,
        allowed_programs: frozenset[str] = DEFAULT_ALLOWED_PROGRAMS,
        denied_path_patterns: tuple[str, ...] = DEFAULT_DENIED_PATTERNS,
        *,
        allow_unconfined_commands: bool = False,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        if not self.workspace_root.exists() or not self.workspace_root.is_dir():
            raise ValueError(f"workspace_root must be an existing directory: {self.workspace_root}")
        self.allowed_actions = allowed_actions if allowed_actions is not None else frozenset(ActionType)
        self.allowed_programs = allowed_programs
        self.denied_path_patterns = denied_path_patterns
        self.allow_unconfined_commands = allow_unconfined_commands

    def validate_path(self, rel_path: str, *, must_exist: bool = True) -> Path:
        """Confine a path strictly inside workspace_root and block sensitive files."""
        if not isinstance(rel_path, str) or not rel_path:
            raise PolicyViolationError("Path must be a non-empty string", vector="invalid_path")
        if _CONTROL_OR_NULL_RE.search(rel_path):
            raise PolicyViolationError("Control or null byte in path", vector="null_byte_injection")

        candidate = Path(rel_path)
        win_candidate = PureWindowsPath(rel_path)
        if candidate.is_absolute() or candidate.drive or win_candidate.is_absolute() or win_candidate.drive:
            raise PolicyViolationError(
                f"Absolute paths are forbidden: {rel_path}",
                vector="absolute_path_escape",
            )
        if ".." in candidate.parts or ".." in win_candidate.parts:
            raise PolicyViolationError(
                f"Parent traversal '..' is forbidden: {rel_path}",
                vector="path_traversal",
            )

        resolved = (self.workspace_root / candidate).resolve()
        try:
            rel_resolved = resolved.relative_to(self.workspace_root)
        except ValueError as exc:
            raise PolicyViolationError(
                f"Path escapes workspace root (symlink or traversal): {rel_path}",
                vector="symlink_escape",
            ) from exc

        rel_posix = rel_resolved.as_posix()
        name = resolved.name
        if self._matches_denied_pattern(rel_posix, name):
            raise PolicyViolationError(
                f"Access to sensitive path is forbidden: {rel_posix}",
                vector="sensitive_path_access",
            )

        if must_exist and not resolved.exists():
            raise PolicyViolationError(f"Path does not exist: {rel_path}", vector="missing_path")
        return resolved

    def _validate_flag_safe(self, token: str, label: str = "token") -> None:
        if _CONTROL_OR_NULL_RE.search(token):
            raise PolicyViolationError(f"Control or null byte in {label}", vector="null_byte_injection")
        if token.startswith("-"):
            raise PolicyViolationError(
                f"Flag injection blocked in {label}: {token!r}",
                vector="flag_injection",
            )

    def authorize_and_compile(
        self,
        action: TypedAction,
        pending_created_paths: set[Path] | None = None,
    ) -> tuple[str, ...]:
        """Validate a TypedAction against policy and compile its argv tuple."""
        if action.action_type not in self.allowed_actions:
            raise PolicyViolationError(
                f"Action type {action.action_type.value} is not permitted",
                vector="action_not_allowed",
            )

        if isinstance(action, ReadFileAction):
            resolved = self.validate_path(action.path, must_exist=False)
            if not resolved.exists() and (pending_created_paths is None or resolved not in pending_created_paths):
                raise PolicyViolationError(f"Path does not exist: {action.path}", vector="missing_path")
            if resolved.exists() and not resolved.is_file():
                raise PolicyViolationError(f"Not a regular file: {action.path}", vector="not_a_file")
            return ("builtin:read_file", str(resolved), str(action.start_line), str(action.end_line))

        if isinstance(action, WriteFileAction):
            resolved = self.validate_path(action.path, must_exist=False)
            if resolved.exists() and resolved.is_dir():
                raise PolicyViolationError(f"Target is a directory: {action.path}", vector="is_directory")
            if resolved.exists() and not action.overwrite:
                raise PolicyViolationError(f"File already exists: {action.path}", vector="overwrite_denied")
            if pending_created_paths is not None:
                pending_created_paths.add(resolved)
            return ("builtin:write_file", str(resolved))

        if isinstance(action, EditFileAction):
            resolved = self.validate_path(action.path, must_exist=False)
            if not resolved.exists() and (pending_created_paths is None or resolved not in pending_created_paths):
                raise PolicyViolationError(f"Path does not exist: {action.path}", vector="missing_path")
            if resolved.exists() and not resolved.is_file():
                raise PolicyViolationError(f"Not a regular file: {action.path}", vector="not_a_file")
            return ("builtin:edit_file", str(resolved))

        if isinstance(action, ListDirAction):
            resolved = self.validate_path(action.path, must_exist=True)
            if not resolved.is_dir():
                raise PolicyViolationError(f"Not a directory: {action.path}", vector="not_a_dir")
            return ("builtin:list_dir", str(resolved), str(action.max_entries))

        if isinstance(action, SearchTextAction):
            self._validate_flag_safe(action.query, label="search query")
            resolved = self.validate_path(action.path, must_exist=True)
            return ("builtin:search_text", str(resolved), action.query)

        if isinstance(action, GitStatusAction):
            argv = self._base_git_argv()
            argv.append("status")
            if action.short:
                argv.append("--short")
            return tuple(argv)

        if isinstance(action, GitDiffAction):
            argv = self._base_git_argv()
            argv.extend(["diff", "--no-ext-diff", "--no-textconv"])
            if action.staged:
                argv.append("--staged")
            if action.path is not None:
                self._validate_flag_safe(action.path, label="git diff path")
                resolved = self.validate_path(action.path, must_exist=True)
                argv.extend(["--", str(resolved.relative_to(self.workspace_root).as_posix())])
            return tuple(argv)

        if isinstance(action, RunCommandAction):
            prog = action.program.strip()
            if prog in UNCONFINED_INTERPRETER_PROGRAMS and not self.allow_unconfined_commands:
                raise PolicyViolationError(
                    f"Program {prog!r} is an unconfined interpreter/tool that can bypass workspace "
                    "confinement and sensitive-file protections. Pass allow_unconfined_commands=True "
                    "and include it in allowed_programs only inside an externally sandboxed environment.",
                    vector="unconfined_interpreter_blocked",
                )
            if prog not in self.allowed_programs:
                raise PolicyViolationError(
                    f"Program {prog!r} is not in allowed_programs: {sorted(self.allowed_programs)}",
                    vector="program_not_allowed",
                )
            self._validate_program_args(prog, action.args)
            for arg in action.args:
                self._validate_command_arg(arg)
            if prog == "python":
                return (sys.executable, *action.args)
            if prog == "pytest":
                return (sys.executable, "-m", "pytest", *action.args)
            return (prog, *action.args)

        raise PolicyViolationError(f"Unsupported action: {type(action).__name__}", vector="unsupported_action")

    def git_config_overrides(self) -> tuple[tuple[str, str], ...]:
        """Return safe git config overrides that disable untrusted repo drivers and filters."""
        overrides: dict[str, str] = {
            "core.fsmonitor": "false",
            "core.hooksPath": "",
            "diff.external": "",
            "core.pager": "",
            "core.sshCommand": "",
            "core.askPass": "",
            "status.submoduleSummary": "false",
            "diff.submodule": "short",
        }
        git_env = {
            k: os.environ[k]
            for k in ("PATH", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "LANG", "LC_ALL")
            if k in os.environ
        }
        git_env["GIT_TERMINAL_PROMPT"] = "0"
        git_env["GIT_CONFIG_NOSYSTEM"] = "1"
        git_env["GIT_CONFIG_GLOBAL"] = os.devnull
        try:
            proc = subprocess.run(
                [
                    "git",
                    "--no-pager",
                    "-c",
                    "core.fsmonitor=false",
                    "-c",
                    "core.hooksPath=",
                    "-c",
                    "core.pager=",
                    "config",
                    "--local",
                    "--includes",
                    "--list",
                    "--name-only",
                    "-z",
                ],
                cwd=str(self.workspace_root),
                env=git_env,
                capture_output=True,
                check=False,
                timeout=5,
            )
        except (FileNotFoundError, OSError, subprocess.SubprocessError):
            proc = None

        if proc is not None and proc.returncode == 0 and proc.stdout:
            for raw_key in proc.stdout.split(b"\0"):
                key = raw_key.decode("utf-8", errors="replace").strip()
                if not key or _CONTROL_OR_NULL_RE.search(key):
                    continue
                lower = key.lower()
                if lower.startswith("diff."):
                    suffix = lower.rsplit(".", 1)[-1]
                    if suffix in {"command", "textconv", "external"}:
                        overrides.setdefault(key, "")
                elif lower.startswith("filter."):
                    suffix = lower.rsplit(".", 1)[-1]
                    if suffix in {"clean", "smudge", "process"}:
                        overrides.setdefault(key, "")
                    elif suffix == "required":
                        overrides.setdefault(key, "false")
                elif lower.startswith("pager."):
                    overrides.setdefault(key, "false")

        return tuple(overrides.items())

    def _base_git_argv(self) -> list[str]:
        """Build hardened git prefix that suppresses repo-defined drivers, filters, and pagers."""
        overrides = self.git_config_overrides()
        argv = [
            "git",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=",
            "-c",
            "diff.external=",
            "--no-pager",
        ]
        seen = {"core.fsmonitor", "core.hooksPath", "diff.external"}
        for key, value in overrides:
            if key in seen or "=" in key:
                continue
            seen.add(key)
            argv.extend(["-c", f"{key}={value}"])
        return argv

    def _matches_denied_pattern(self, rel_posix: str, name: str) -> bool:
        parts = PurePosixPath(rel_posix).parts
        if any(part.lower() == ".git" for part in parts):
            return True
        if len(parts) >= 2 and parts[0].lower() == ".monoshell" and parts[1].lower() in {"sessions", "config.json"}:
            return True
        for pattern in self.denied_path_patterns:
            if fnmatch.fnmatch(rel_posix, pattern) or fnmatch.fnmatch(name, pattern):
                return True
        return False

    def _validate_command_arg(self, arg: str) -> None:
        """Validate a RunCommandAction argument against ParseGap, escapes, and sensitive paths."""
        ParseGapGuard.validate_arg(arg)
        candidates = [arg]
        if "=" in arg:
            _, rhs = arg.split("=", 1)
            if rhs:
                candidates.append(rhs)

        for token in candidates:
            path_obj = Path(token)
            win_obj = PureWindowsPath(token)
            if ".." in path_obj.parts or ".." in win_obj.parts:
                raise PolicyViolationError(
                    f"Parent traversal '..' forbidden in argument: {arg}",
                    vector="path_traversal",
                )
            if (
                path_obj.is_absolute()
                or path_obj.drive
                or win_obj.is_absolute()
                or win_obj.drive
                or PurePosixPath(token).is_absolute()
            ):
                raise PolicyViolationError(
                    f"Absolute paths are forbidden in command arguments: {arg}",
                    vector="absolute_path_escape",
                )

            norm_posix = token.replace("\\", "/")
            while norm_posix.startswith("./"):
                norm_posix = norm_posix[2:]
            basename = PureWindowsPath(token).name or path_obj.name
            if self._matches_denied_pattern(norm_posix, basename):
                raise PolicyViolationError(
                    f"Access to sensitive path is forbidden in command argument: {arg}",
                    vector="sensitive_path_access",
                )

            if not token.startswith("-"):
                candidate_path = self.workspace_root / token
                if candidate_path.is_symlink() or candidate_path.exists():
                    resolved = candidate_path.resolve()
                    try:
                        rel_resolved = resolved.relative_to(self.workspace_root)
                    except ValueError as exc:
                        raise PolicyViolationError(
                            f"Command argument escapes workspace root (symlink): {arg}",
                            vector="symlink_escape",
                        ) from exc
                    if self._matches_denied_pattern(rel_resolved.as_posix(), resolved.name):
                        raise PolicyViolationError(
                            f"Access to sensitive path is forbidden in command argument: {arg}",
                            vector="sensitive_path_access",
                        )

    @staticmethod
    def _validate_program_args(prog: str, args: tuple[str, ...]) -> None:
        """Block inline code-execution and confinement-bypass flags per program."""
        if prog in {"python", "python3"}:
            for arg in args:
                if arg in {"-c", "--command"} or (
                    arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]
                ):
                    raise PolicyViolationError(
                        f"Inline code execution flag {arg!r} is forbidden for {prog}",
                        vector="inline_code_execution",
                    )
        elif prog == "node":
            for arg in args:
                flag = arg.split("=", 1)[0]
                if flag in {"-e", "--eval", "-p", "--print", "-r", "--require", "--import"}:
                    raise PolicyViolationError(
                        f"Inline code/module execution flag {arg!r} is forbidden for node",
                        vector="inline_code_execution",
                    )
        elif prog == "git":
            for idx, arg in enumerate(args):
                flag = arg.split("=", 1)[0]
                if (
                    flag in {"-C", "-c", "--git-dir", "--work-tree", "--config-env", "--exec-path"}
                    or arg.startswith(("-C", "-c"))
                ):
                    raise PolicyViolationError(
                        f"Git override flag {arg!r} is forbidden in run_command",
                        vector="dangerous_flag_exec",
                    )
                if idx == 0 and arg == "config":
                    raise PolicyViolationError(
                        "Direct 'git config' access is forbidden in run_command",
                        vector="sensitive_path_access",
                    )

