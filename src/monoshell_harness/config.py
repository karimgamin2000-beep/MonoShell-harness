"""Configuration loading and persistence for MonoShell-harness."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ._fsutil import ensure_inside_workspace, safe_read_text, safe_write_text

USER_CONFIG_REL = Path(".monoshell") / "config.json"
WORKSPACE_CONFIG_REL = Path(".monoshell") / "config.json"


@dataclass
class MonoShellConfig:
    """Persistent configuration stored in user or workspace `.monoshell/config.json`."""

    provider: str | None = None
    model: str | None = None
    api_base: str | None = None
    max_turns: int = 25
    auto_compact_threshold: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MonoShellConfig:
        """Create a MonoShellConfig from a dictionary, applying defaults for missing keys."""
        raw_max_turns = data.get("max_turns", 25)
        max_turns = int(raw_max_turns) if raw_max_turns is not None else 25
        raw_threshold = data.get("auto_compact_threshold")
        auto_compact_threshold = int(raw_threshold) if raw_threshold is not None else None
        return cls(
            provider=data.get("provider"),
            model=data.get("model"),
            api_base=data.get("api_base"),
            max_turns=max_turns,
            auto_compact_threshold=auto_compact_threshold,
        )


def get_config_paths(
    workspace_root: Path | None = None,
    user_config_path: Path | None = None,
) -> dict[str, Path]:
    """Return user and workspace config file paths."""
    user_path = user_config_path or (Path.home() / USER_CONFIG_REL)
    paths: dict[str, Path] = {"user": user_path}
    if workspace_root is not None:
        paths["workspace"] = workspace_root.resolve() / WORKSPACE_CONFIG_REL
    return paths


def _read_config_file(path: Path, *, workspace_root: Path | None = None) -> dict[str, Any]:
    if workspace_root is not None:
        ensure_inside_workspace(workspace_root, path.parent)
        ensure_inside_workspace(workspace_root, path)
    if not path.exists():
        return {}
    raw = safe_read_text(workspace_root, path) if workspace_root is not None else path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid config file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError(f"Config file {path} must contain a JSON object.")
    return data


def load_config(
    workspace_root: Path | None = None,
    user_config_path: Path | None = None,
) -> MonoShellConfig:
    """Load merged configuration: defaults -> ~/.monoshell/config.json -> workspace .monoshell/config.json."""
    merged: dict[str, Any] = {}
    paths = get_config_paths(workspace_root=workspace_root, user_config_path=user_config_path)

    for key in ("user", "workspace"):
        path = paths.get(key)
        if path is None:
            continue
        if key == "workspace" and workspace_root is not None:
            if path.is_symlink() or path.parent.is_symlink() or path.exists():
                ensure_inside_workspace(workspace_root, path.parent)
                ensure_inside_workspace(workspace_root, path)
            if not path.exists():
                continue
            layer = _read_config_file(path, workspace_root=workspace_root)
        else:
            if not path.exists():
                continue
            layer = _read_config_file(path)
        for field_name, value in layer.items():
            if value is not None or field_name == "auto_compact_threshold":
                merged[field_name] = value

    return MonoShellConfig.from_dict(merged)


def save_config(
    config: MonoShellConfig,
    workspace_root: Path | None = None,
    scope: str = "workspace",
    user_config_path: Path | None = None,
) -> Path:
    """Save configuration to workspace or user `.monoshell/config.json` and return its path."""
    paths = get_config_paths(workspace_root=workspace_root, user_config_path=user_config_path)
    payload = json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n"
    if scope == "user":
        target = paths["user"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload, encoding="utf-8")
        return target
    if scope == "workspace":
        if "workspace" not in paths or workspace_root is None:
            raise ValueError("workspace_root is required when saving workspace config.")
        target = paths["workspace"]
        safe_write_text(workspace_root, target, payload)
        return target
    raise ValueError(f"Unknown config scope {scope!r}. Expected 'workspace' or 'user'.")


def resolve_effective_config(
    workspace_root: Path | None = None,
    *,
    provider: str | None = None,
    model: str | None = None,
    api_base: str | None = None,
    max_turns: int | None = None,
    auto_compact_threshold: int | None = None,
    user_config_path: Path | None = None,
) -> MonoShellConfig:
    """Merge persisted config with explicit CLI/runtime overrides."""
    base = load_config(workspace_root=workspace_root, user_config_path=user_config_path)
    return MonoShellConfig(
        provider=provider if provider is not None else base.provider,
        model=model if model is not None else base.model,
        api_base=api_base if api_base is not None else base.api_base,
        max_turns=max_turns if max_turns is not None else base.max_turns,
        auto_compact_threshold=(
            auto_compact_threshold
            if auto_compact_threshold is not None
            else base.auto_compact_threshold
        ),
    )
