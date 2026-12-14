"""Positive capability policy and ParseGap defense for MonoShell-harness."""

from __future__ import annotations

import fnmatch
import re
import sys
from pathlib import Path, PureWindowsPath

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

DEFAULT_ALLOWED_PROGRAMS: frozenset[str] = frozenset({
    "python",
    "pytest",
    "uv",
    "git",
    "ruff",
    "node",
    "npm",
    "npx",
    "pip",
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
        ".git/config",
        ".git/credentials",
    )

    def __init__(
        self,
        workspace_root: Path | str,
        allowed_actions: frozenset[ActionType] | None = None,
        allowed_programs: frozenset[str] = DEFAULT_ALLOWED_PROGRAMS,
        denied_path_patterns: tuple[str, ...] = DEFAULT_DENIED_PATTERNS,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        if not self.workspace_root.exists() or not self.workspace_root.is_dir():
            raise ValueError(f"workspace_root must be an existing directory: {self.workspace_root}")
        self.allowed_actions = allowed_actions if allowed_actions is not None else frozenset(ActionType)
        self.allowed_programs = allowed_programs
        self.denied_path_patterns = denied_path_patterns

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
        for pattern in self.denied_path_patterns:
            if fnmatch.fnmatch(rel_posix, pattern) or fnmatch.fnmatch(name, pattern):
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
            argv = ["git", "status"]
            if action.short:
                argv.append("--short")
            return tuple(argv)

        if isinstance(action, GitDiffAction):
            argv = ["git", "diff"]
            if action.staged:
                argv.append("--staged")
            if action.path is not None:
                self._validate_flag_safe(action.path, label="git diff path")
                resolved = self.validate_path(action.path, must_exist=True)
                argv.extend(["--", str(resolved.relative_to(self.workspace_root).as_posix())])
            return tuple(argv)

        if isinstance(action, RunCommandAction):
            prog = action.program.strip()
            if prog not in self.allowed_programs:
                raise PolicyViolationError(
                    f"Program {prog!r} is not in allowed_programs: {sorted(self.allowed_programs)}",
                    vector="program_not_allowed",
                )
            for arg in action.args:
                ParseGapGuard.validate_arg(arg)
                if ".." in Path(arg).parts or ".." in PureWindowsPath(arg).parts:
                    raise PolicyViolationError(
                        f"Parent traversal '..' forbidden in argument: {arg}",
                        vector="path_traversal",
                    )
            if prog == "python":
                return (sys.executable, *action.args)
            if prog == "pytest":
                return (sys.executable, "-m", "pytest", *action.args)
            return (prog, *action.args)

        raise PolicyViolationError(f"Unsupported action: {type(action).__name__}", vector="unsupported_action")
