"""Self-editable transcript memory stored inside the workspace."""

from __future__ import annotations

import json
from pathlib import Path

from ._fsutil import safe_read_text, safe_write_text
from .providers.base import Message


class TranscriptMemory:
    """Persists conversation messages to a workspace file the model can edit itself."""

    def __init__(self, workspace_root: Path, rel_path: str = ".monoshell/transcript.json") -> None:
        self.workspace_root = workspace_root.resolve()
        self.rel_path = rel_path
        self.file_path = self.workspace_root / rel_path
        self._last_written_text: str | None = None

    def save(self, messages: list[Message]) -> None:
        payload = [m.to_dict() for m in messages]
        text = json.dumps(payload, indent=2, ensure_ascii=False)
        safe_write_text(self.workspace_root, self.file_path, text)
        self._last_written_text = text

    def load(self) -> list[Message]:
        if not self.file_path.exists():
            return []
        raw = safe_read_text(self.workspace_root, self.file_path)
        data = json.loads(raw)
        if not isinstance(data, list):
            return []
        return [Message.from_dict(item) for item in data if isinstance(item, dict)]

    def sync_from_disk_if_edited(self, current_messages: list[Message]) -> list[Message]:
        """If the model modified the transcript file on disk, reload its version."""
        if not self.file_path.exists():
            return current_messages
        disk_text = safe_read_text(self.workspace_root, self.file_path)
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

    @classmethod
    def compact_messages(cls, messages: list[Message], keep_recent: int = 6) -> list[Message]:
        """Summarize older messages into a compact note while preserving recent turns."""
        compacted, _ = cls.compact_messages_with_offset(messages, keep_recent=keep_recent)
        return compacted

    @staticmethod
    def compact_messages_with_offset(messages: list[Message], keep_recent: int = 6) -> tuple[list[Message], int]:
        """Compact older messages and return `(compacted_messages, split_idx)`."""
        if keep_recent < 1 or len(messages) <= keep_recent:
            return list(messages), 0

        # Avoid splitting an assistant tool_calls message from its following tool results.
        split_idx = len(messages) - keep_recent
        while split_idx > 0 and messages[split_idx].role == "tool":
            split_idx -= 1
        if split_idx <= 1:
            return list(messages), 0

        older = messages[:split_idx]
        recent = messages[split_idx:]
        user_prompts = [m.content.strip() for m in older if m.role == "user" and m.content.strip()]
        tool_count = sum(len(m.tool_calls) for m in older if m.tool_calls)
        summary_lines = [
            f"[Auto-compacted {len(older)} earlier messages ({tool_count} tool calls)]",
        ]
        if user_prompts:
            summary_lines.append("Earlier user requests: " + " | ".join(p[:120] for p in user_prompts[:5]))
        last_assistant = next(
            (m.content.strip() for m in reversed(older) if m.role == "assistant" and m.content.strip()),
            "",
        )
        if last_assistant:
            summary_lines.append(f"Last assistant note: {last_assistant[:240]}")

        summary_text = "\n".join(summary_lines)
        if recent and recent[0].role == "user" and any(m.role == "assistant" for m in older):
            merged_content = f"{summary_text}\n\n{recent[0].content}"
            compacted_msg = Message(role="user", content=merged_content)
            return [compacted_msg, *recent[1:]], split_idx + 1

        compacted_msg = Message(role="user", content=summary_text)
        return [compacted_msg, *recent], split_idx
