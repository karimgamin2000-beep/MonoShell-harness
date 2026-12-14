"""Core MonoShell-harness agent loop."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .memory import TranscriptMemory
from .meter import TurnMeter
from .providers.base import LLMProvider, Message, ToolCall
from .security.executor import ShellPlanExecutor
from .security.models import ActionPlan, ExecutionResult, PolicyViolationError
from .security.policy import CapabilityPolicy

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
    ) -> None:
        self.provider = provider
        self.config = config
        self.policy = policy or CapabilityPolicy(config.workspace_root)
        self.executor = ShellPlanExecutor(self.policy)
        self.memory = TranscriptMemory(config.workspace_root, config.transcript_rel_path)
        self.meter = meter or TurnMeter()
        self.on_tool_call = on_tool_call
        self.on_meter = on_meter
        self.messages: list[Message] = []
        self.system_prompt = load_system_prompt(config.transcript_rel_path)

    def load_previous_session(self) -> int:
        self.messages = self.memory.load()
        return len(self.messages)

    def clear_session(self) -> None:
        self.messages = []
        self.memory.save(self.messages)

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

    def run_task(self, user_prompt: str) -> str:
        """Run the autonomous agent loop for one user prompt until final answer or max_turns."""
        self.messages.append(Message(role="user", content=user_prompt))
        self.memory.save(self.messages)

        final_reply = ""
        for turn in range(1, self.config.max_turns + 1):
            self.messages = self.memory.sync_from_disk_if_edited(self.messages)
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

        return final_reply
