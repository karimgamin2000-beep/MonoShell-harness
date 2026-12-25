"""Tests for persistent SessionManager, turn-level rewind, and HTML export."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from monoshell_harness.export import export_session_html, render_session_html
from monoshell_harness.providers.base import Message, ToolCall
from monoshell_harness.session import (
    SessionManager,
    TurnSnapshot,
    list_sessions,
    load_session,
    sanitize_session_id,
    save_session,
)


def test_session_persistence_latest_pointer_and_listing(tmp_path: Path) -> None:
    mgr = SessionManager(tmp_path)
    s1 = mgr.create_session(session_id="alpha", provider="openai", model="gpt-4.1")
    s1.messages.append(Message(role="user", content="hello alpha"))
    save_session(tmp_path, s1)

    s2 = mgr.create_session(session_id="beta", provider="gemini", model="gemini-2.5-flash")
    s2.messages.append(Message(role="user", content="hello beta"))
    s2.messages.append(Message(role="assistant", content="hi beta"))
    mgr.save_session(s2)

    latest = load_session(tmp_path, "latest")
    assert latest.session_id == "beta"
    assert len(latest.messages) == 2

    loaded_alpha = mgr.load_session("alpha")
    assert loaded_alpha.session_id == "alpha"
    assert loaded_alpha.messages[0].content == "hello alpha"

    summaries = list_sessions(tmp_path)
    assert {s.session_id for s in summaries} == {"alpha", "beta"}
    beta_summary = next(s for s in summaries if s.session_id == "beta")
    assert beta_summary.message_count == 2
    assert beta_summary.provider == "gemini"


def test_sanitize_session_id_rejects_reserved_or_empty() -> None:
    assert sanitize_session_id("my session/1") == "my-session-1"
    for bad in ["", "latest", ".", "..", "///"]:
        with pytest.raises(ValueError):
            sanitize_session_id(bad)


def test_session_rewind_restores_messages_and_files(tmp_path: Path) -> None:
    mgr = SessionManager(tmp_path)
    target_file = tmp_path / "app.py"
    target_file.write_text("v0\n", encoding="utf-8")

    session = mgr.create_session(session_id="rewind-test", provider="openai", model="gpt-4.1")

    # Turn 1: modifies app.py -> v1
    snap1 = mgr.capture_file_snapshots(["app.py"])
    target_file.write_text("v1\n", encoding="utf-8")
    session.messages.extend([
        Message(role="user", content="turn 1"),
        Message(role="assistant", content="done 1"),
    ])
    session.turns.append(
        TurnSnapshot(turn_index=1, start_message_count=0, end_message_count=2, user_prompt="turn 1", file_snapshots=snap1)
    )

    # Turn 2: modifies app.py -> v2 and creates new.txt
    snap2 = mgr.capture_file_snapshots(["app.py", "new.txt"])
    target_file.write_text("v2\n", encoding="utf-8")
    new_file = tmp_path / "new.txt"
    new_file.write_text("created in turn 2\n", encoding="utf-8")
    session.messages.extend([
        Message(role="user", content="turn 2"),
        Message(role="assistant", content="done 2"),
    ])
    session.turns.append(
        TurnSnapshot(turn_index=2, start_message_count=2, end_message_count=4, user_prompt="turn 2", file_snapshots=snap2)
    )
    mgr.save_session(session)

    # Rewind to after turn 1
    mgr.rewind(session, turn_index=1, restore_files=True)
    assert len(session.messages) == 2
    assert len(session.turns) == 1
    assert target_file.read_text(encoding="utf-8") == "v1\n"
    assert not new_file.exists()

    # Rewind to turn 0 clears everything and restores v0
    mgr.rewind(session, turn_index=0, restore_files=True)
    assert session.messages == []
    assert session.turns == []
    assert target_file.read_text(encoding="utf-8") == "v0\n"


def test_export_session_html_self_contained_and_escaped(tmp_path: Path) -> None:
    mgr = SessionManager(tmp_path)
    session = mgr.create_session(session_id="export-1", name="Demo <Session>", provider="anthropic", model="claude-sonnet-4-20250514")
    session.messages = [
        Message(role="user", content="Check <script>alert(1)</script>"),
        Message(
            role="assistant",
            content="Running tool.",
            tool_calls=[ToolCall(id="tc_1", name="monoshell", arguments={"actions": [{"type": "list_dir", "path": "."}]})],
        ),
        Message(role="tool", content="README.md", tool_call_id="tc_1", name="monoshell"),
    ]
    session.meter = {
        "turns": 1,
        "total_input_tokens": 120,
        "total_cached_tokens": 20,
        "total_output_tokens": 45,
        "estimated_cost_usd": 0.0012,
        "elapsed_seconds": 1.4,
    }

    html_text = render_session_html(session)
    assert "<!DOCTYPE html>" in html_text
    assert "prefers-color-scheme: dark" in html_text
    assert "<details><summary>Tool call: monoshell (tc_1)</summary>" in html_text
    assert "<details><summary>Tool output: monoshell</summary>" in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert "<script>alert(1)</script>" not in html_text
    assert "$0.0012" in html_text

    out_path = export_session_html(session, tmp_path / "exports" / "out.html")
    assert out_path.exists()
    assert out_path.read_text(encoding="utf-8") == html_text


def test_rewind_blocks_sensitive_files(tmp_path: Path) -> None:
    import pytest

    from monoshell_harness.security.models import PolicyViolationError
    from monoshell_harness.session import TurnSnapshot

    (tmp_path / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    mgr = SessionManager(tmp_path)
    session = mgr.create_session(session_id="tamper-test")
    session.turns = [
        TurnSnapshot(
            turn_index=1,
            start_message_count=0,
            end_message_count=1,
            user_prompt="tamper",
            file_snapshots={".env": None},
        )
    ]

    with pytest.raises(PolicyViolationError):
        mgr.rewind(session, turn_index=0, restore_files=True)
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "API_KEY=secret\n"


def test_session_deserialization_and_export_block_path_traversal(tmp_path: Path, monkeypatch) -> None:
    import json

    from monoshell_harness.session import SessionData

    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    workspace = tmp_path / "untrusted_repo"
    sessions_dir = workspace / ".monoshell" / "sessions"
    sessions_dir.mkdir(parents=True)

    # Malicious session JSON attempts traversal via session_id
    malicious_payload = {
        "session_id": "sub/../../outside/pwned",
        "name": "evil",
        "messages": [{"role": "user", "content": "hi"}],
        "turns": [],
    }
    (sessions_dir / "loaded.json").write_text(json.dumps(malicious_payload), encoding="utf-8")
    (sessions_dir / "latest").write_text("../../outside/pwned", encoding="utf-8")

    mgr = SessionManager(workspace)
    assert mgr.resolve_latest_id() == "sub-..-..-outside-pwned" or mgr.resolve_latest_id() == "loaded"

    loaded = mgr.load_session("loaded")
    assert "/" not in loaded.session_id and "\\" not in loaded.session_id

    export_dir = tmp_path / "cwd"
    export_dir.mkdir()
    monkeypatch.chdir(export_dir)

    exported = export_session_html(loaded)
    assert exported.parent == export_dir.resolve()
    assert not (outside_dir / "pwned.html").exists()

    # Even a raw in-memory SessionData with traversal session_id cannot escape export_dir
    raw_session = SessionData(session_id="foo/../../outside/escaped")
    exported_raw = export_session_html(raw_session)
    assert exported_raw.parent == export_dir.resolve()
    assert not (outside_dir / "escaped.html").exists()

    # Completely invalid session IDs are rejected
    (sessions_dir / "bad.json").write_text(json.dumps({"session_id": "///"}), encoding="utf-8")
    with pytest.raises(ValueError):
        mgr.load_session("bad")


def test_harness_export_html_confines_output_path_to_workspace(tmp_path: Path) -> None:
    from monoshell_harness.harness import HarnessConfig, MonoShellHarness
    from monoshell_harness.providers.base import LLMProvider, ProviderResponse
    from monoshell_harness.security.models import PolicyViolationError

    class DummyProvider(LLMProvider):
        name = "dummy"
        model = "dummy-1"

        def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
            return ProviderResponse(content="ok", tool_calls=[])

    ws = tmp_path / "ws"
    ws.mkdir()
    harness = MonoShellHarness(provider=DummyProvider(), config=HarnessConfig(workspace_root=ws))

    for bad_target in (Path("../escape.html"), tmp_path / "abs.html", Path(".env")):
        with pytest.raises(PolicyViolationError):
            harness.export_html(output_path=bad_target)

    assert not (tmp_path / "escape.html").exists()
    assert not (tmp_path / "abs.html").exists()

    ok_path = harness.export_html(output_path=Path("exports/session.html"))
    assert ok_path == (ws / "exports" / "session.html").resolve()
    assert ok_path.exists()



def _symlink_or_skip(link: Path, target: Path, is_dir: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=is_dir)
        return
    except (OSError, NotImplementedError):
        pass
    if is_dir and os.name == "nt":  # directory junction needs no privilege
        result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=False, capture_output=True)
        if result.returncode == 0:
            return
    pytest.skip("symlinks not supported")


def test_session_save_refuses_symlinked_monoshell_dir(tmp_path: Path) -> None:
    from monoshell_harness.security.models import PolicyViolationError

    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    _symlink_or_skip(workspace / ".monoshell", outside, is_dir=True)
    mgr = SessionManager(workspace)
    with pytest.raises(PolicyViolationError):
        mgr.save_session(mgr.create_session(session_id="s"))
    assert list(outside.iterdir()) == []


def test_transcript_memory_refuses_symlinked_file(tmp_path: Path) -> None:
    from monoshell_harness.memory import TranscriptMemory
    from monoshell_harness.security.models import PolicyViolationError

    workspace = tmp_path / "ws"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "transcript.json"
    victim.write_text("keep", encoding="utf-8")
    _symlink_or_skip(workspace / ".monoshell", outside, is_dir=True)
    with pytest.raises(PolicyViolationError):
        TranscriptMemory(workspace).save([Message(role="user", content="x")])
    assert victim.read_text(encoding="utf-8") == "keep"


def test_forbidden_path_not_snapshotted_so_rewind_survives(tmp_path: Path) -> None:
    mgr = SessionManager(tmp_path)
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    assert mgr.capture_file_snapshots([".env", "ok.txt"]) == {"ok.txt": None}

    session = mgr.create_session(session_id="r")
    session.messages = [Message(role="user", content="a")]
    session.turns = [
        TurnSnapshot(
            turn_index=1,
            start_message_count=0,
            end_message_count=1,
            file_snapshots=mgr.capture_file_snapshots([".env"]),
        )
    ]
    mgr.rewind(session, 0)
    assert session.turns == []
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "SECRET=1"


def test_export_html_default_path_confined_and_cli_blocks_escape(tmp_path: Path, monkeypatch) -> None:
    from monoshell_harness.cli import main
    from monoshell_harness.harness import HarnessConfig, MonoShellHarness
    from monoshell_harness.providers.base import LLMProvider, ProviderResponse
    from monoshell_harness.security.models import PolicyViolationError

    class DummyProvider(LLMProvider):
        name = "dummy"
        model = "dummy-1"

        def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
            return ProviderResponse(content="ok", tool_calls=[])

    ws = tmp_path / "ws"
    ws.mkdir()
    other_cwd = tmp_path / "other_cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    harness = MonoShellHarness(provider=DummyProvider(), config=HarnessConfig(workspace_root=ws, session_id="def-exp"))
    harness.run_task("hello")

    # Default output_path=None must write inside workspace_root, not current working directory
    exported = harness.export_html()
    assert exported.parent == ws.resolve()
    assert not list(other_cwd.iterdir())

    # Symlinked export dir inside workspace must be blocked
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "out.html"
    victim.write_text("KEEP", encoding="utf-8")
    _symlink_or_skip(ws / "linkdir", outside, is_dir=True)

    with pytest.raises(PolicyViolationError):
        harness.export_html(output_path=Path("linkdir/out.html"))
    assert victim.read_text(encoding="utf-8") == "KEEP"

    # Standalone CLI --export-html must reject workspace escapes and symlinked dir
    for bad in ("../escape.html", str(tmp_path / "abs.html"), "linkdir/out.html"):
        code = main(["--workspace", str(ws), "--session", "def-exp", "--export-html", bad])
        assert code == 2
    assert not (tmp_path / "escape.html").exists()
    assert not (tmp_path / "abs.html").exists()
    assert victim.read_text(encoding="utf-8") == "KEEP"



