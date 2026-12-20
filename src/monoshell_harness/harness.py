"""Core MonoShell-harness agent loop."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .config import MonoShellConfig
from .export import export_session_html
from .memory import TranscriptMemory
from .meter import TurnMeter
from .providers.base import LLMProvider, Message, ProviderError, ToolCall
from .security.executor import ShellPlanExecutor
from .security.models import ActionPlan, ExecutionResult, PolicyViolationError
from .security.policy import CapabilityPolicy
from .session import (
    SessionData,
    SessionManager,
    TurnSnapshot,
    remap_message_count_after_compaction,
)

_PROMPT_PATH = Path(__file__).resolve().parent / "prompt.md"


def load_system_prompt(transcript_rel_path: str = ".monoshell/transcript.json") -> str:
    template = _PROMPT_PATH.read_text(encoding="utf-8")
    return template.replace("{transcript_path}", transcript_rel_path)


def format_execution_results(results: list[ExecutionResult]) -> str:
    """Format typed ActionPlan results compactly for the model."""
    blocks: list[str] = []
    for idx, res in enumerate(results, start=1):
        header = f"[{idx}] {res.action_type.value} exit={res.exit_code} ({res.duration_ms:.1f}ms)"
        parts = [header]
        if res.stdout:
            parts.append(f"stdout:\n{res.stdout}")
        if res.stderr:
            parts.append(f"stderr:\n{res.stderr}")
        blocks.append("\n".join(parts))
    return "\n---\n".join(blocks)


@dataclass
class HarnessConfig:
    workspace_root: Path
    max_turns: int = 25
    transcript_rel_path: str = ".monoshell/transcript.json"
    auto_compact_threshold: int | None = None
    session_id: str | None = None
    track_file_snapshots: bool = True

    @classmethod
    def from_monoshell_config(
        cls,
        workspace_root: Path,
        cfg: MonoShellConfig,
        *,
        session_id: str | None = None,
        transcript_rel_path: str = ".monoshell/transcript.json",
        track_file_snapshots: bool = True,
    ) -> HarnessConfig:
        """Build a HarnessConfig from a loaded MonoShellConfig."""
        return cls(
            workspace_root=workspace_root,
            max_turns=cfg.max_turns,
            transcript_rel_path=transcript_rel_path,
            auto_compact_threshold=cfg.auto_compact_threshold,
            session_id=session_id,
            track_file_snapshots=track_file_snapshots,
        )


class MonoShellHarness:
    """Minimalist, secure-by-design single-tool coding agent harness."""

    def __init__(
        self,
        provider: LLMProvider,
        config: HarnessConfig,
        policy: CapabilityPolicy | None = None,
        meter: TurnMeter | None = None,
        on_tool_call: Callable[[ToolCall, str], None] | None = None,
        on_meter: Callable[[str], None] | None = None,
        session_manager: SessionManager | None = None,
    ) -> None:
        self.provider = provider
        self.config = config
        self.policy = policy or CapabilityPolicy(config.workspace_root)
        self.executor = ShellPlanExecutor(self.policy)
        self.memory = TranscriptMemory(config.workspace_root, config.transcript_rel_path)
        self.meter = meter or TurnMeter.from_model(
            model=getattr(provider, "model", None),
            provider=getattr(provider, "name", None),
        )
        self.on_tool_call = on_tool_call
        self.on_meter = on_meter
        self.session_manager = session_manager or SessionManager(config.workspace_root)
        self.messages: list[Message] = []
        self.system_prompt = load_system_prompt(config.transcript_rel_path)
        self.session: SessionData = self._init_session(config.session_id)

    def _init_session(self, session_id: str | None) -> SessionData:
        if session_id:
            try:
                loaded = self.session_manager.load_session(session_id)
                self.messages = list(loaded.messages)
                return loaded
            except FileNotFoundError:
                pass
        return self.session_manager.create_session(
            session_id=session_id,
            provider=getattr(self.provider, "name", ""),
            model=getattr(self.provider, "model", ""),
        )

    def _sync_and_save_session(self) -> None:
        self.session.provider = getattr(self.provider, "name", self.session.provider)
        self.session.model = getattr(self.provider, "model", self.session.model)
        self.session.messages = list(self.messages)
        ctx_chars = self.memory.context_char_count(self.messages)
        self.session.meter = self.meter.summary(ctx_chars)
        self.session_manager.save_session(self.session)

    def load_previous_session(self) -> int:
        self.messages = self.memory.load()
        self.session.messages = list(self.messages)
        return len(self.messages)

    def load_session(self, session_id: str = "latest") -> int:
        """Load a named or latest persistent session into the harness."""
        loaded = self.session_manager.load_session(session_id)
        self.session = loaded
        self.messages = list(loaded.messages)
        self.memory.save(self.messages)
        return len(self.messages)

    def clear_session(self) -> None:
        self.messages = []
        self.memory.save(self.messages)
        self.session = self.session_manager.create_session(
            provider=getattr(self.provider, "name", ""),
            model=getattr(self.provider, "model", ""),
        )

    def rewind(self, turn_index: int, *, restore_files: bool = True) -> int:
        """Rewind the current session to `turn_index` and sync transcript memory."""
        self.session_manager.rewind(self.session, turn_index, restore_files=restore_files)
        self.messages = list(self.session.messages)
        self.memory.save(self.messages)
        return len(self.messages)

    def export_html(self, output_path: Path | None = None, *, title: str | None = None) -> Path:
        """Export the current session to a self-contained HTML file confined to the workspace."""
        self.session.messages = list(self.messages)
        ctx_chars = self.memory.context_char_count(self.messages)
        self.session.meter = self.meter.summary(ctx_chars)
        if output_path is not None:
            candidate = Path(output_path)
            if candidate.is_absolute():
                resolved_cand = candidate.resolve()
                try:
                    rel_str = resolved_cand.relative_to(self.policy.workspace_root).as_posix()
                except ValueError as exc:
                    raise PolicyViolationError(
                        f"Export path escapes workspace root: {output_path}",
                        vector="absolute_path_escape",
                    ) from exc
                resolved_target = self.policy.validate_path(rel_str, must_exist=False)
            else:
                resolved_target = self.policy.validate_path(str(candidate), must_exist=False)
        else:
            resolved_target = None
        return export_session_html(self.session, output_path=resolved_target, title=title)

    def _compact_and_reconcile(self, keep_recent: int = 6) -> int:
        compacted, split_idx = self.memory.compact_messages_with_offset(
            self.messages,
            keep_recent=keep_recent,
        )
        self.messages = compacted
        if split_idx > 1:
            self.session_manager.reconcile_compaction(self.session, split_idx)
        self.memory.save(self.messages)
        return split_idx

    def compact_history(self, keep_recent: int = 6) -> int:
        """Compact older messages into a summary note, reconciling session turns and persisting."""
        self._compact_and_reconcile(keep_recent=keep_recent)
        self._sync_and_save_session()
        return len(self.messages)

    def _collect_mutating_paths(self, tc: ToolCall) -> list[str]:
        if tc.name != "monoshell" or not isinstance(tc.arguments, dict):
            return []
        actions = tc.arguments.get("actions")
        if not isinstance(actions, list):
            return []
        paths: list[str] = []
        for action in actions:
            if not isinstance(action, dict):
                continue
            if action.get("type") in {"write_file", "edit_file"} and isinstance(action.get("path"), str):
                paths.append(action["path"])
        return paths

    def _execute_tool_call(self, tc: ToolCall, turn_index: int) -> str:
        if tc.name != "monoshell":
            return f"Error: unknown tool {tc.name!r}. Only 'monoshell' is available."
        try:
            plan = ActionPlan.from_dict(tc.arguments, default_plan_id=f"turn-{turn_index}")
            results = self.executor.execute_plan(plan)
            return format_execution_results(results)
        except PolicyViolationError as exc:
            return f"PolicyViolationError ({exc.vector}): {exc.reason}"
        except (OSError, ValueError, TypeError) as exc:
            return f"ExecutionError: {exc}"

    def _strip_incomplete_tool_turn(self, start_msg_count: int) -> None:
        """Remove trailing incomplete assistant(tool_calls)/tool messages after an interruption."""
        floor = 0 if start_msg_count > len(self.messages) else start_msg_count
        while len(self.messages) > floor:
            last = self.messages[-1]
            if last.role == "tool":
                # Check if the preceding assistant message has matching tool responses.
                break
            if last.role == "assistant" and last.tool_calls:
                self.messages.pop()
                continue
            break

        # Also if we interrupted mid-tool-loop (some tool responses appended, not all),
        # trim back to the last assistant message with tool_calls.
        for idx in range(len(self.messages) - 1, floor - 1, -1):
            msg = self.messages[idx]
            if msg.role == "assistant" and msg.tool_calls:
                expected_ids = {tc.id for tc in msg.tool_calls}
                got_ids = {
                    m.tool_call_id
                    for m in self.messages[idx + 1 :]
                    if m.role == "tool" and m.tool_call_id is not None
                }
                if not expected_ids.issubset(got_ids):
                    del self.messages[idx:]
                break

    def _record_turn_snapshot(
        self,
        user_turn_index: int,
        start_msg_count: int,
        user_prompt: str,
        pre_turn_files: dict[str, str | None],
    ) -> None:
        self.session.turns.append(
            TurnSnapshot(
                turn_index=user_turn_index,
                start_message_count=start_msg_count,
                end_message_count=len(self.messages),
                user_prompt=user_prompt,
                file_snapshots=pre_turn_files,
            )
        )
        self.memory.save(self.messages)
        self._sync_and_save_session()

    def run_task(self, user_prompt: str) -> str:
        """Run the autonomous agent loop for one user prompt until final answer or max_turns."""
        start_msg_count = len(self.messages)
        user_turn_index = max((t.turn_index for t in self.session.turns), default=0) + 1
        pre_turn_files: dict[str, str | None] = {}

        self.messages.append(Message(role="user", content=user_prompt))
        self.memory.save(self.messages)

        final_reply = ""
        try:
            for turn in range(1, self.config.max_turns + 1):
                self.messages = self.memory.sync_from_disk_if_edited(self.messages)
                threshold = self.config.auto_compact_threshold
                if threshold is not None and self.memory.context_char_count(self.messages) >= threshold:
                    split_idx = self._compact_and_reconcile()
                    if split_idx > 1:
                        start_msg_count = remap_message_count_after_compaction(start_msg_count, split_idx)

                response = self.provider.complete(self.system_prompt, self.messages)
                self.meter.record(response.usage)

                self.messages.append(
                    Message(
                        role="assistant",
                        content=response.content,
                        tool_calls=response.tool_calls,
                    )
                )

                if not response.tool_calls:
                    self.memory.save(self.messages)
                    meter_line = self.meter.format_line(self.memory.context_char_count(self.messages))
                    if self.on_meter:
                        self.on_meter(meter_line)
                    final_reply = response.content
                    break

                for tc in response.tool_calls:
                    if self.config.track_file_snapshots:
                        mutating_paths = self._collect_mutating_paths(tc)
                        if mutating_paths:
                            snaps = self.session_manager.capture_file_snapshots(mutating_paths)
                            for rel_path, content in snaps.items():
                                pre_turn_files.setdefault(rel_path, content)

                    output = self._execute_tool_call(tc, turn)
                    if self.on_tool_call:
                        self.on_tool_call(tc, output)
                    # Append tool result (and reload if the model edited transcript.json).
                    self.messages = self.memory.sync_from_disk_if_edited(self.messages)
                    meter_line = self.meter.format_line(self.memory.context_char_count(self.messages))
                    self.messages.append(
                        Message(
                            role="tool",
                            content=f"{output}\n\n{meter_line}",
                            tool_call_id=tc.id,
                            name=tc.name,
                        )
                    )
                    if self.on_meter:
                        self.on_meter(meter_line)

                self.memory.save(self.messages)
            else:
                final_reply = (
                    f"Reached max_turns ({self.config.max_turns}) without a final non-tool response. "
                    f"Last output: {json.dumps(self.messages[-1].content)}"
                )
        except (KeyboardInterrupt, ProviderError):
            self._strip_incomplete_tool_turn(start_msg_count)
            self._record_turn_snapshot(user_turn_index, start_msg_count, user_prompt, pre_turn_files)
            raise

        self._record_turn_snapshot(user_turn_index, start_msg_count, user_prompt, pre_turn_files)
        return final_reply
