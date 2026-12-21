"""Filesystem helpers that keep writes confined to the workspace."""

from __future__ import annotations

from pathlib import Path

from .security.models import PolicyViolationError


def ensure_inside_workspace(workspace_root: Path, path: Path) -> Path:
    """Return `path` if neither it nor any parent below the root is a symlink escaping the root.

    Raises PolicyViolationError when resolution leaves `workspace_root`.
    """
    root = workspace_root.resolve()
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise PolicyViolationError(
            f"Path escapes workspace root (symlink): {path}",
            vector="symlink_escape",
        ) from exc
    if path.is_symlink():
        raise PolicyViolationError(f"Refusing to use symlink: {path}", vector="symlink_escape")
    return resolved


def safe_write_text(workspace_root: Path, path: Path, text: str) -> None:
    """Write text to `path` only if it stays inside the workspace (no symlink escape)."""
    ensure_inside_workspace(workspace_root, path.parent)
    ensure_inside_workspace(workspace_root, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ensure_inside_workspace(workspace_root, path.parent)
    path.write_text(text, encoding="utf-8")


def safe_read_text(workspace_root: Path, path: Path) -> str:
    """Read text from `path` only if it stays inside the workspace."""
    ensure_inside_workspace(workspace_root, path)
    return path.read_text(encoding="utf-8")
