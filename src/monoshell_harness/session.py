"""Persistent named/ID sessions and turn-level rewind for MonoShell-harness."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ._fsutil import safe_read_text, safe_write_text
from .providers.base import Message
from .security.models import PolicyViolationError

_SAFE_ID_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sanitize_session_id(raw_id: str) -> str:
    """Sanitize a session ID or name into a safe filename stem."""
    cleaned = _SAFE_ID_RE.sub("-", raw_id.strip()).strip(".-")
    if not cleaned or cleaned in {"latest", ".", ".."}:
        raise ValueError(f"Invalid session id: {raw_id!r}")
    return cleaned


def remap_message_count_after_compaction(count: int, split_idx: int) -> int:
    """Adjust a saved message-count boundary after `split_idx` messages collapse to 1 summary."""
    if split_idx <= 1 or count <= 0:
        return count
    if count <= split_idx:
        return 1
    return count - split_idx + 1


@dataclass
class TurnSnapshot:
    """Snapshot of message count and pre-turn file contents for a single turn."""

    turn_index: int
    start_message_count: int
    end_message_count: int
    timestamp: str = field(default_factory=_utc_now_iso)
    user_prompt: str = ""
    file_snapshots: dict[str, str | None] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn_index": self.turn_index,
            "start_message_count": self.start_message_count,
            "end_message_count": self.end_message_count,
            "timestamp": self.timestamp,
            "user_prompt": self.user_prompt,
            "file_snapshots": self.file_snapshots,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TurnSnapshot:
        return cls(
            turn_index=int(data["turn_index"]),
            start_message_count=int(data.get("start_message_count", 0)),
            end_message_count=int(data.get("end_message_count", 0)),
            timestamp=str(data.get("timestamp", "")),
            user_prompt=str(data.get("user_prompt", "")),
            file_snapshots=dict(data.get("file_snapshots", {})),
        )


@dataclass
class SessionData:
    """Full persisted state for a MonoShell session."""

    session_id: str
    name: str | None = None
    created_at: str = field(default_factory=_utc_now_iso)
    updated_at: str = field(default_factory=_utc_now_iso)
    provider: str = ""
    model: str = ""
    messages: list[Message] = field(default_factory=list)
    turns: list[TurnSnapshot] = field(default_factory=list)
    meter: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "name": self.name,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "provider": self.provider,
            "model": self.model,
            "messages": [m.to_dict() for m in self.messages],
            "turns": [t.to_dict() for t in self.turns],
            "meter": self.meter,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionData:
        return cls(
            session_id=sanitize_session_id(str(data["session_id"])),
            name=data.get("name"),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
            provider=str(data.get("provider", "")),
            model=str(data.get("model", "")),
            messages=[Message.from_dict(m) for m in data.get("messages", []) if isinstance(m, dict)],
            turns=[TurnSnapshot.from_dict(t) for t in data.get("turns", []) if isinstance(t, dict)],
            meter=dict(data.get("meter", {})),
        )


@dataclass(frozen=True)
class SessionSummary:
    """Lightweight metadata for listing saved sessions."""

    session_id: str
    name: str | None
    created_at: str
    updated_at: str
    provider: str
    model: str
    message_count: int
    turn_count: int


class SessionManager:
    """Manages persistent sessions under `.monoshell/sessions/<id>.json`."""

    def __init__(self, workspace_root: Path) -> None:
        self.workspace_root = workspace_root.resolve()
        self.sessions_dir = self.workspace_root / ".monoshell" / "sessions"
        self.latest_pointer = self.sessions_dir / "latest"

    def _session_path(self, session_id: str) -> Path:
        safe_id = sanitize_session_id(session_id)
        return self.sessions_dir / f"{safe_id}.json"

    def create_session(
        self,
        session_id: str | None = None,
        name: str | None = None,
        provider: str = "",
        model: str = "",
    ) -> SessionData:
        """Create a new in-memory SessionData with a unique or sanitized ID."""
        if session_id:
            resolved_id = sanitize_session_id(session_id)
        else:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            resolved_id = f"{stamp}-{uuid.uuid4().hex[:6]}"
        now = _utc_now_iso()
        return SessionData(
            session_id=resolved_id,
            name=name or session_id,
            created_at=now,
            updated_at=now,
            provider=provider,
            model=model,
        )

    def save_session(self, session: SessionData) -> Path:
        """Persist a session to `.monoshell/sessions/<id>.json` and update `latest`."""
        session.updated_at = _utc_now_iso()
        target = self._session_path(session.session_id)
        safe_write_text(
            self.workspace_root,
            target,
            json.dumps(session.to_dict(), indent=2, ensure_ascii=False) + "\n",
        )
        safe_write_text(self.workspace_root, self.latest_pointer, session.session_id)
        return target

    def resolve_latest_id(self) -> str | None:
        """Return the latest session ID from the `latest` pointer or most recent file."""
        if self.latest_pointer.exists():
            try:
                candidate = safe_read_text(self.workspace_root, self.latest_pointer).strip()
            except PolicyViolationError:
                candidate = ""
            if candidate:
                try:
                    safe_candidate = sanitize_session_id(candidate)
                except ValueError:
                    safe_candidate = ""
                if safe_candidate and (self.sessions_dir / f"{safe_candidate}.json").exists():
                    return safe_candidate
        summaries = self.list_sessions()
        return summaries[0].session_id if summaries else None

    def load_session(self, session_id: str = "latest") -> SessionData:
        """Load a session by ID, or `'latest'` for the most recent session."""
        target_id = self.resolve_latest_id() if session_id == "latest" else session_id
        if not target_id:
            raise FileNotFoundError("No saved sessions found.")
        path = self._session_path(target_id)
        if not path.exists():
            raise FileNotFoundError(f"Session {target_id!r} not found at {path}.")
        data = json.loads(safe_read_text(self.workspace_root, path))
        return SessionData.from_dict(data)

    def list_sessions(self) -> list[SessionSummary]:
        """List all saved sessions sorted by `updated_at` descending."""
        if not self.sessions_dir.exists():
            return []
        summaries: list[SessionSummary] = []
        for path in self.sessions_dir.glob("*.json"):
            try:
                data = json.loads(safe_read_text(self.workspace_root, path))
                safe_id = sanitize_session_id(str(data.get("session_id", path.stem)))
                summaries.append(
                    SessionSummary(
                        session_id=safe_id,
                        name=data.get("name"),
                        created_at=str(data.get("created_at", "")),
                        updated_at=str(data.get("updated_at", "")),
                        provider=str(data.get("provider", "")),
                        model=str(data.get("model", "")),
                        message_count=len(data.get("messages", [])),
                        turn_count=len(data.get("turns", [])),
                    )
                )
            except (OSError, json.JSONDecodeError, TypeError, ValueError, PolicyViolationError):
                continue
        summaries.sort(key=lambda s: s.updated_at, reverse=True)
        return summaries

    def capture_file_snapshots(self, rel_paths: list[str]) -> dict[str, str | None]:
        """Read current workspace file contents (or None if absent) prior to modification."""
        from .security.policy import CapabilityPolicy

        policy = CapabilityPolicy(self.workspace_root)
        snapshots: dict[str, str | None] = {}
        for rel in rel_paths:
            try:
                candidate = policy.validate_path(rel, must_exist=False)
            except PolicyViolationError:
                # Forbidden/sensitive paths are never mutated, so never snapshot them.
                continue
            try:
                norm_rel = candidate.relative_to(self.workspace_root).as_posix()
            except ValueError:
                continue
            if norm_rel in snapshots:
                continue
            if candidate.exists() and candidate.is_file():
                try:
                    snapshots[norm_rel] = candidate.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
            elif not candidate.exists():
                snapshots[norm_rel] = None
        return snapshots

    @staticmethod
    def reconcile_compaction(session: SessionData, split_idx: int) -> None:
        """Adjust recorded TurnSnapshot message boundaries after compacting `split_idx` messages."""
        if split_idx <= 1:
            return
        for snap in session.turns:
            snap.start_message_count = remap_message_count_after_compaction(snap.start_message_count, split_idx)
            snap.end_message_count = remap_message_count_after_compaction(snap.end_message_count, split_idx)

    def rewind(
        self,
        session: SessionData,
        turn_index: int,
        *,
        restore_files: bool = True,
    ) -> SessionData:
        """Roll back `session` to the state after `turn_index` (0 clears all turns)."""
        if turn_index < 0:
            raise ValueError("turn_index must be >= 0.")

        turns_to_undo = sorted(
            (t for t in session.turns if t.turn_index > turn_index),
            key=lambda t: t.turn_index,
            reverse=True,
        )

        if restore_files:
            from .security.policy import CapabilityPolicy

            policy = CapabilityPolicy(self.workspace_root)
            for snap in turns_to_undo:
                for rel_path, original_content in snap.file_snapshots.items():
                    target = policy.validate_path(rel_path, must_exist=False)
                    if original_content is None:
                        if target.exists() and target.is_file():
                            target.unlink()
                    else:
                        safe_write_text(self.workspace_root, target, original_content)

        kept_turns = sorted(
            (t for t in session.turns if t.turn_index <= turn_index),
            key=lambda t: t.turn_index,
        )
        if turn_index == 0 or not kept_turns:
            session.messages = []
            session.turns = []
        else:
            cutoff = min(kept_turns[-1].end_message_count, len(session.messages))
            session.messages = session.messages[:cutoff]
            session.turns = kept_turns

        self.save_session(session)
        return session


def list_sessions(workspace_root: Path) -> list[SessionSummary]:
    """Convenience wrapper to list sessions in `workspace_root`."""
    return SessionManager(workspace_root).list_sessions()


def load_session(workspace_root: Path, session_id: str = "latest") -> SessionData:
    """Convenience wrapper to load a session from `workspace_root`."""
    return SessionManager(workspace_root).load_session(session_id)


def save_session(workspace_root: Path, session: SessionData) -> Path:
    """Convenience wrapper to save a session in `workspace_root`."""
    return SessionManager(workspace_root).save_session(session)
