"""Typed action models for MonoShell-harness (no raw shell strings allowed)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PolicyViolationError(PermissionError):
    """Raised when an action or plan violates the ShellPlan capability policy."""

    def __init__(self, reason: str, vector: str = "policy_violation") -> None:
        super().__init__(reason)
        self.reason = reason
        self.vector = vector


class ActionType(str, Enum):
    READ_FILE = "read_file"
    WRITE_FILE = "write_file"
    EDIT_FILE = "edit_file"
    LIST_DIR = "list_dir"
    SEARCH_TEXT = "search_text"
    GIT_STATUS = "git_status"
    GIT_DIFF = "git_diff"
    RUN_COMMAND = "run_command"


@dataclass(frozen=True)
class ReadFileAction:
    path: str
    start_line: int = 1
    end_line: int = 200
    action_type: ActionType = field(default=ActionType.READ_FILE, init=False)

    def __post_init__(self) -> None:
        if self.start_line < 1 or self.end_line < self.start_line:
            raise PolicyViolationError(
                f"Invalid line range: {self.start_line}..{self.end_line}",
                vector="invalid_range",
            )


@dataclass(frozen=True)
class WriteFileAction:
    path: str
    content: str
    overwrite: bool = True
    action_type: ActionType = field(default=ActionType.WRITE_FILE, init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.content, str):
            raise PolicyViolationError("content must be a string", vector="invalid_content")


@dataclass(frozen=True)
class EditFileAction:
    path: str
    target: str
    replacement: str
    action_type: ActionType = field(default=ActionType.EDIT_FILE, init=False)

    def __post_init__(self) -> None:
        if not self.target:
            raise PolicyViolationError("target must be non-empty", vector="invalid_edit")


@dataclass(frozen=True)
class ListDirAction:
    path: str = "."
    max_entries: int = 200
    action_type: ActionType = field(default=ActionType.LIST_DIR, init=False)

    def __post_init__(self) -> None:
        if not 1 <= self.max_entries <= 2000:
            raise PolicyViolationError(
                f"max_entries out of bounds: {self.max_entries}",
                vector="invalid_bounds",
            )


@dataclass(frozen=True)
class SearchTextAction:
    query: str
    path: str = "."
    case_sensitive: bool = True
    max_matches: int = 100
    action_type: ActionType = field(default=ActionType.SEARCH_TEXT, init=False)

    def __post_init__(self) -> None:
        if not self.query or len(self.query) > 256:
            raise PolicyViolationError(
                "Search query must be 1..256 characters",
                vector="invalid_query",
            )
        if not 1 <= self.max_matches <= 1000:
            raise PolicyViolationError(
                f"max_matches out of bounds: {self.max_matches}",
                vector="invalid_bounds",
            )


@dataclass(frozen=True)
class GitStatusAction:
    short: bool = True
    action_type: ActionType = field(default=ActionType.GIT_STATUS, init=False)


@dataclass(frozen=True)
class GitDiffAction:
    path: str | None = None
    staged: bool = False
    action_type: ActionType = field(default=ActionType.GIT_DIFF, init=False)


@dataclass(frozen=True)
class RunCommandAction:
    program: str
    args: tuple[str, ...] = ()
    timeout_seconds: int = 30
    action_type: ActionType = field(default=ActionType.RUN_COMMAND, init=False)

    def __post_init__(self) -> None:
        if not self.program or not isinstance(self.program, str):
            raise PolicyViolationError("program must be a non-empty string", vector="invalid_program")
        if not 1 <= self.timeout_seconds <= 300:
            raise PolicyViolationError(
                f"timeout_seconds out of bounds: {self.timeout_seconds}",
                vector="invalid_timeout",
            )


TypedAction = (
    ReadFileAction
    | WriteFileAction
    | EditFileAction
    | ListDirAction
    | SearchTextAction
    | GitStatusAction
    | GitDiffAction
    | RunCommandAction
)


def parse_action(raw: dict[str, Any]) -> TypedAction:
    """Parse a JSON dict from an LLM tool call into a validated TypedAction."""
    if not isinstance(raw, dict):
        raise PolicyViolationError("Each action must be an object", vector="invalid_action")
    kind = raw.get("type") or raw.get("action_type")
    if kind == ActionType.READ_FILE.value:
        return ReadFileAction(
            path=str(raw.get("path", "")),
            start_line=int(raw.get("start_line", 1)),
            end_line=int(raw.get("end_line", 200)),
        )
    if kind == ActionType.WRITE_FILE.value:
        return WriteFileAction(
            path=str(raw.get("path", "")),
            content=raw.get("content", ""),
            overwrite=bool(raw.get("overwrite", True)),
        )
    if kind == ActionType.EDIT_FILE.value:
        return EditFileAction(
            path=str(raw.get("path", "")),
            target=str(raw.get("target", "")),
            replacement=str(raw.get("replacement", "")),
        )
    if kind == ActionType.LIST_DIR.value:
        return ListDirAction(
            path=str(raw.get("path", ".")),
            max_entries=int(raw.get("max_entries", 200)),
        )
    if kind == ActionType.SEARCH_TEXT.value:
        return SearchTextAction(
            query=str(raw.get("query", "")),
            path=str(raw.get("path", ".")),
            case_sensitive=bool(raw.get("case_sensitive", True)),
            max_matches=int(raw.get("max_matches", 100)),
        )
    if kind == ActionType.GIT_STATUS.value:
        return GitStatusAction(short=bool(raw.get("short", True)))
    if kind == ActionType.GIT_DIFF.value:
        return GitDiffAction(
            path=raw.get("path"),
            staged=bool(raw.get("staged", False)),
        )
    if kind == ActionType.RUN_COMMAND.value:
        raw_args = raw.get("args", ())
        if not isinstance(raw_args, (list, tuple)):
            raise PolicyViolationError("args must be a list of strings", vector="invalid_args")
        return RunCommandAction(
            program=str(raw.get("program", "")),
            args=tuple(str(a) for a in raw_args),
            timeout_seconds=int(raw.get("timeout_seconds", 30)),
        )
    raise PolicyViolationError(f"Unknown action type: {kind!r}", vector="unknown_action")


@dataclass(frozen=True)
class ActionPlan:
    """An ordered sequence of typed actions with no shell interpreter."""

    plan_id: str
    actions: tuple[TypedAction, ...]
    stop_on_error: bool = True

    def __post_init__(self) -> None:
        if not self.plan_id:
            raise PolicyViolationError("plan_id must be non-empty", vector="invalid_plan")
        if not self.actions:
            raise PolicyViolationError("ActionPlan must contain at least one action", vector="empty_plan")
        if len(self.actions) > 32:
            raise PolicyViolationError("ActionPlan cannot exceed 32 actions", vector="plan_too_large")

    @classmethod
    def from_dict(cls, data: dict[str, Any], default_plan_id: str = "turn-plan") -> ActionPlan:
        """Build an ActionPlan from an LLM tool-call payload."""
        if not isinstance(data, dict):
            raise PolicyViolationError("Tool arguments must be a JSON object", vector="invalid_plan")
        if "command" in data or "cmd" in data or "bash" in data:
            from .policy import ParseGapGuard

            raw_cmd = str(data.get("command") or data.get("cmd") or data.get("bash") or "")
            ParseGapGuard.reject_raw_shell(raw_cmd)
        raw_actions = data.get("actions")
        if not isinstance(raw_actions, list):
            raise PolicyViolationError("ActionPlan requires an 'actions' list", vector="invalid_plan")
        parsed = tuple(parse_action(item) for item in raw_actions)
        return cls(
            plan_id=str(data.get("plan_id") or default_plan_id),
            actions=parsed,
            stop_on_error=bool(data.get("stop_on_error", True)),
        )


@dataclass(frozen=True)
class ExecutionResult:
    """Result of executing a single validated TypedAction."""

    action_type: ActionType
    argv: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: float
