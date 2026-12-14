"""Typed ShellPlan security layer (no raw shell execution)."""

from .executor import MAX_OUTPUT_CHARS, ShellPlanExecutor, truncate_output
from .models import (
    ActionPlan,
    ActionType,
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
from .policy import CapabilityPolicy, ParseGapGuard

__all__ = [
    "MAX_OUTPUT_CHARS",
    "ActionPlan",
    "ActionType",
    "CapabilityPolicy",
    "EditFileAction",
    "ExecutionResult",
    "GitDiffAction",
    "GitStatusAction",
    "ListDirAction",
    "ParseGapGuard",
    "PolicyViolationError",
    "ReadFileAction",
    "RunCommandAction",
    "SearchTextAction",
    "ShellPlanExecutor",
    "TypedAction",
    "WriteFileAction",
    "truncate_output",
]
