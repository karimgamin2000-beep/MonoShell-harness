"""Typed ShellPlan security layer (no raw shell execution)."""

from .executor import ShellPlanExecutor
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
]
