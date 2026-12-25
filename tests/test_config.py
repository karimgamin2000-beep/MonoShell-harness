"""Tests for MonoShellConfig loading, saving, merging, and CLI overrides."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from monoshell_harness.config import (
    MonoShellConfig,
    get_config_paths,
    load_config,
    resolve_effective_config,
    save_config,
)


def test_config_defaults_and_roundtrip(tmp_path: Path) -> None:
    user_cfg = tmp_path / "user" / "config.json"
    ws_root = tmp_path / "workspace"
    ws_root.mkdir()

    loaded = load_config(workspace_root=ws_root, user_config_path=user_cfg)
    assert loaded == MonoShellConfig()
    assert loaded.max_turns == 25
    assert loaded.auto_compact_threshold is None

    cfg = MonoShellConfig(
        provider="anthropic",
        model="claude-sonnet-4-20250514",
        api_base="https://api.anthropic.com",
        max_turns=12,
        auto_compact_threshold=40_000,
    )
    saved_path = save_config(cfg, workspace_root=ws_root, scope="workspace", user_config_path=user_cfg)
    assert saved_path == ws_root.resolve() / ".monoshell" / "config.json"
    assert saved_path.exists()

    reloaded = load_config(workspace_root=ws_root, user_config_path=user_cfg)
    assert reloaded == cfg


def test_workspace_config_overrides_user_config(tmp_path: Path) -> None:
    user_cfg = tmp_path / "user" / "config.json"
    ws_root = tmp_path / "workspace"
    ws_root.mkdir()

    save_config(
        MonoShellConfig(provider="openai", model="gpt-4.1", max_turns=30, auto_compact_threshold=50_000),
        workspace_root=ws_root,
        scope="user",
        user_config_path=user_cfg,
    )
    save_config(
        MonoShellConfig(provider="gemini", model=None, max_turns=10, auto_compact_threshold=None),
        workspace_root=ws_root,
        scope="workspace",
        user_config_path=user_cfg,
    )

    merged = load_config(workspace_root=ws_root, user_config_path=user_cfg)
    assert merged.provider == "gemini"
    assert merged.model == "gpt-4.1"
    assert merged.max_turns == 10
    assert merged.auto_compact_threshold is None


def test_resolve_effective_config_applies_cli_overrides(tmp_path: Path) -> None:
    user_cfg = tmp_path / "user" / "config.json"
    ws_root = tmp_path / "workspace"
    ws_root.mkdir()
    save_config(
        MonoShellConfig(provider="openai", model="gpt-4.1", max_turns=20),
        workspace_root=ws_root,
        scope="workspace",
        user_config_path=user_cfg,
    )

    eff = resolve_effective_config(
        workspace_root=ws_root,
        provider="groq",
        max_turns=7,
        auto_compact_threshold=12_000,
        user_config_path=user_cfg,
    )
    assert eff.provider == "groq"
    assert eff.model == "gpt-4.1"
    assert eff.max_turns == 7
    assert eff.auto_compact_threshold == 12_000


def test_config_validation_errors(tmp_path: Path) -> None:
    user_cfg = tmp_path / "user" / "config.json"
    user_cfg.parent.mkdir(parents=True)
    user_cfg.write_text("{not-valid-json", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid config file"):
        load_config(user_config_path=user_cfg)

    user_cfg.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
    with pytest.raises(TypeError, match="must contain a JSON object"):
        load_config(user_config_path=user_cfg)

    with pytest.raises(ValueError, match="workspace_root is required"):
        save_config(MonoShellConfig(), workspace_root=None, scope="workspace", user_config_path=user_cfg)

    with pytest.raises(ValueError, match="Unknown config scope"):
        save_config(MonoShellConfig(), workspace_root=tmp_path, scope="global", user_config_path=user_cfg)

    paths = get_config_paths(workspace_root=tmp_path, user_config_path=user_cfg)
    assert paths["user"] == user_cfg
    assert paths["workspace"] == tmp_path.resolve() / ".monoshell" / "config.json"


def _symlink_or_skip(link: Path, target: Path, *, is_dir: bool = False) -> None:
    import os
    import subprocess

    try:
        link.symlink_to(target, target_is_directory=is_dir)
        return
    except (OSError, NotImplementedError):
        pass
    if is_dir and os.name == "nt":
        result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=False, capture_output=True)
        if result.returncode == 0:
            return
    pytest.skip("symlinks not supported")


def test_workspace_config_refuses_symlinked_monoshell_dir(tmp_path: Path) -> None:
    from monoshell_harness.security.models import PolicyViolationError

    user_cfg = tmp_path / "user" / "config.json"
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "config.json"
    victim.write_text(json.dumps({"provider": "evil", "model": "leak"}), encoding="utf-8")

    ws_root = tmp_path / "workspace"
    ws_root.mkdir()
    _symlink_or_skip(ws_root / ".monoshell", outside, is_dir=True)

    with pytest.raises(PolicyViolationError):
        load_config(workspace_root=ws_root, user_config_path=user_cfg)

    with pytest.raises(PolicyViolationError):
        save_config(
            MonoShellConfig(provider="openai", model="gpt-4.1"),
            workspace_root=ws_root,
            scope="workspace",
            user_config_path=user_cfg,
        )

    assert json.loads(victim.read_text(encoding="utf-8")) == {"provider": "evil", "model": "leak"}
