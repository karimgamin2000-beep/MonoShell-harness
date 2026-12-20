"""Direct OS / builtin execution for validated ShellPlan actions (shell=False)."""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from .models import (
    ActionPlan,
    EditFileAction,
    ExecutionResult,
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
from .policy import CapabilityPolicy

_SAFE_ENV_KEYS: tuple[str, ...] = (
    "PATH",
    "SYSTEMROOT",
    "COMSPEC",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
    "VIRTUAL_ENV",
)


MAX_OUTPUT_CHARS = 16_000


def truncate_output(text: str, max_chars: int = MAX_OUTPUT_CHARS) -> str:
    """Truncate large stdout/stderr strings so they never blow up LLM context."""
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    notice = f"\n...[output truncated: showed {{kept}} of {len(text)} chars]"
    # Reserve space for the notice; if max_chars is tiny, hard-slice.
    max_notice_len = len(notice.format(kept=max_chars))
    if max_chars <= max_notice_len:
        return text[:max_chars]
    kept = max_chars - max_notice_len
    return text[:kept] + notice.format(kept=kept)


def _build_sanitized_env() -> dict[str, str]:
    """Return a minimal environment without API secrets or dynamic linker overrides."""
    return {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}


class ShellPlanExecutor:
    """Executes typed ActionPlans without invoking any shell interpreter."""

    def __init__(
        self,
        policy: CapabilityPolicy,
        default_timeout_seconds: int = 30,
        max_output_chars: int = MAX_OUTPUT_CHARS,
    ) -> None:
        self.policy = policy
        self.default_timeout_seconds = default_timeout_seconds
        self.max_output_chars = max_output_chars
        self.audit_log: list[ExecutionResult] = []

    def execute_action(self, action: TypedAction) -> ExecutionResult:
        argv = self.policy.authorize_and_compile(action)
        start = time.perf_counter()

        if isinstance(action, ReadFileAction):
            result = self._exec_read_file(argv, action)
        elif isinstance(action, WriteFileAction):
            result = self._exec_write_file(argv, action)
        elif isinstance(action, EditFileAction):
            result = self._exec_edit_file(argv, action)
        elif isinstance(action, ListDirAction):
            result = self._exec_list_dir(argv, action)
        elif isinstance(action, SearchTextAction):
            result = self._exec_search_text(argv, action)
        else:
            timeout = action.timeout_seconds if isinstance(action, RunCommandAction) else self.default_timeout_seconds
            env = _build_sanitized_env()
            if isinstance(action, (GitStatusAction, GitDiffAction)):
                env["GIT_TERMINAL_PROMPT"] = "0"
                env["GIT_CONFIG_NOSYSTEM"] = "1"
                env["GIT_CONFIG_GLOBAL"] = os.devnull
                overrides = self.policy.git_config_overrides()
                env["GIT_CONFIG_COUNT"] = str(len(overrides))
                for idx, (key, value) in enumerate(overrides):
                    env[f"GIT_CONFIG_KEY_{idx}"] = key
                    env[f"GIT_CONFIG_VALUE_{idx}"] = value
            try:
                proc = subprocess.run(
                    list(argv),
                    check=False,
                    shell=False,
                    cwd=str(self.policy.workspace_root),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                )
                result = ExecutionResult(
                    action_type=action.action_type,
                    argv=argv,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    duration_ms=(time.perf_counter() - start) * 1000.0,
                )
            except subprocess.TimeoutExpired:
                result = ExecutionResult(
                    action_type=action.action_type,
                    argv=argv,
                    exit_code=124,
                    stdout="",
                    stderr=f"Command timed out after {timeout}s",
                    duration_ms=(time.perf_counter() - start) * 1000.0,
                )
            except FileNotFoundError:
                result = ExecutionResult(
                    action_type=action.action_type,
                    argv=argv,
                    exit_code=127,
                    stdout="",
                    stderr=f"Executable not found: {argv[0]}",
                    duration_ms=(time.perf_counter() - start) * 1000.0,
                )

        if len(result.stdout) > self.max_output_chars or len(result.stderr) > self.max_output_chars:
            result = replace(
                result,
                stdout=truncate_output(result.stdout, self.max_output_chars),
                stderr=truncate_output(result.stderr, self.max_output_chars),
            )

        self.audit_log.append(result)
        return result

    def execute_plan(self, plan: ActionPlan) -> list[ExecutionResult]:
        """Pre-flight authorize every action in the plan before executing any step."""
        pending_created_paths: set[Path] = set()
        for action in plan.actions:
            self.policy.authorize_and_compile(action, pending_created_paths=pending_created_paths)

        results: list[ExecutionResult] = []
        for action in plan.actions:
            res = self.execute_action(action)
            results.append(res)
            if plan.stop_on_error and res.exit_code != 0:
                break
        return results

    @staticmethod
    def _exec_read_file(argv: tuple[str, ...], action: ReadFileAction) -> ExecutionResult:
        start = time.perf_counter()
        target = Path(argv[1])
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        selected = lines[action.start_line - 1 : action.end_line]
        return ExecutionResult(
            action_type=action.action_type,
            argv=argv,
            exit_code=0,
            stdout="\n".join(selected),
            stderr="",
            duration_ms=(time.perf_counter() - start) * 1000.0,
        )

    @staticmethod
    def _exec_write_file(argv: tuple[str, ...], action: WriteFileAction) -> ExecutionResult:
        start = time.perf_counter()
        target = Path(argv[1])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(action.content, encoding="utf-8")
        return ExecutionResult(
            action_type=action.action_type,
            argv=argv,
            exit_code=0,
            stdout=f"Wrote {len(action.content)} chars to {action.path}",
            stderr="",
            duration_ms=(time.perf_counter() - start) * 1000.0,
        )

    @staticmethod
    def _exec_edit_file(argv: tuple[str, ...], action: EditFileAction) -> ExecutionResult:
        start = time.perf_counter()
        target = Path(argv[1])
        original = target.read_text(encoding="utf-8")
        count = original.count(action.target)
        if count == 0:
            return ExecutionResult(
                action_type=action.action_type,
                argv=argv,
                exit_code=1,
                stdout="",
                stderr=f"Target snippet not found in {action.path}",
                duration_ms=(time.perf_counter() - start) * 1000.0,
            )
        updated = original.replace(action.target, action.replacement, 1)
        target.write_text(updated, encoding="utf-8")
        return ExecutionResult(
            action_type=action.action_type,
            argv=argv,
            exit_code=0,
            stdout=f"Replaced 1 occurrence in {action.path} (total matches: {count})",
            stderr="",
            duration_ms=(time.perf_counter() - start) * 1000.0,
        )

    @staticmethod
    def _exec_list_dir(argv: tuple[str, ...], action: ListDirAction) -> ExecutionResult:
        start = time.perf_counter()
        target = Path(argv[1])
        entries = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())
        limited = entries[: action.max_entries]
        return ExecutionResult(
            action_type=action.action_type,
            argv=argv,
            exit_code=0,
            stdout="\n".join(limited),
            stderr="",
            duration_ms=(time.perf_counter() - start) * 1000.0,
        )

    def _exec_search_text(self, argv: tuple[str, ...], action: SearchTextAction) -> ExecutionResult:
        start = time.perf_counter()
        target = Path(argv[1])
        needle = action.query if action.case_sensitive else action.query.lower()
        matches: list[str] = []

        files = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file())
        for file_path in files:
            try:
                rel = file_path.relative_to(self.policy.workspace_root).as_posix()
                self.policy.validate_path(rel, must_exist=True)
            except (PolicyViolationError, ValueError):
                continue

            try:
                content = file_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            for lineno, line in enumerate(content.splitlines(), start=1):
                haystack = line if action.case_sensitive else line.lower()
                if needle in haystack:
                    matches.append(f"{rel}:{lineno}:{line}")
                    if len(matches) >= action.max_matches:
                        break
            if len(matches) >= action.max_matches:
                break

        return ExecutionResult(
            action_type=action.action_type,
            argv=argv,
            exit_code=0,
            stdout="\n".join(matches),
            stderr="",
            duration_ms=(time.perf_counter() - start) * 1000.0,
        )
