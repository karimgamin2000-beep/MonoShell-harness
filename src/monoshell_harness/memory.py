"""Self-editable transcript memory stored inside the workspace."""

from __future__ import annotations

import json
from pathlib import Path

from .providers.base import Message


class TranscriptMemory:
    """Persists conversation messages to a workspace file the model can edit itself."""

    def __init__(self, workspace_root: Path, rel_path: str = ".monoshell/transcript.json") -> None:
        self.workspace_root = workspace_root.resolve()
        self.rel_path = rel_path
        self.file_path = (self.workspace_root / rel_path).resolve()
        self._last_written_text: str | None = None

    def save(self, messages: list[Message]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [m.to_dict() for m in messages]
        text = json.dumps(payload, indent=2, ensure_ascii=False)
        self.file_path.write_text(text, encoding="utf-8")
        self._last_written_text = text

    def load(self) -> list[Message]:
        if not self.file_path.exists():
            return []
        raw = self.file_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, list):
            return []
        return [Message.from_dict(item) for item in data if isinstance(item, dict)]

    def sync_from_disk_if_edited(self, current_messages: list[Message]) -> list[Message]:
        """If the model modified the transcript file on disk, reload its version."""
        if not self.file_path.exists():
            return current_messages
        disk_text = self.file_path.read_text(encoding="utf-8")
        if self._last_written_text is not None and disk_text != self._last_written_text:
            try:
                edited = self.load()
                self._last_written_text = disk_text
                return edited
            except (json.JSONDecodeError, KeyError, TypeError):
                return current_messages
        return current_messages

    @staticmethod
    def context_char_count(messages: list[Message]) -> int:
        return sum(len(m.content) for m in messages)
