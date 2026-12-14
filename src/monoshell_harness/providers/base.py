"""Base provider abstractions and the single monoshell tool schema."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class ProviderError(RuntimeError):
    """Raised when an LLM provider request fails."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Message:
    role: str  # "user", "assistant", "tool"
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            data["tool_calls"] = [
                {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                for tc in self.tool_calls
            ]
        if self.tool_call_id is not None:
            data["tool_call_id"] = self.tool_call_id
        if self.name is not None:
            data["name"] = self.name
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Message:
        tcs = [
            ToolCall(id=tc["id"], name=tc["name"], arguments=tc["arguments"])
            for tc in data.get("tool_calls", [])
        ]
        return cls(
            role=data["role"],
            content=data.get("content", ""),
            tool_calls=tcs,
            tool_call_id=data.get("tool_call_id"),
            name=data.get("name"),
        )


@dataclass(frozen=True)
class UsageStats:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0


@dataclass(frozen=True)
class ProviderResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: UsageStats = field(default_factory=UsageStats)


MONOSHELL_TOOL_SCHEMA: dict[str, Any] = {
    "name": "monoshell",
    "description": (
        "Execute a typed ShellPlan ActionPlan inside the workspace (shell=False). "
        "Supported action types: read_file, write_file, edit_file, list_dir, "
        "search_text, git_status, git_diff, run_command."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "plan_id": {
                "type": "string",
                "description": "Short identifier for this action plan.",
            },
            "stop_on_error": {
                "type": "boolean",
                "description": "Stop executing remaining actions if one fails.",
            },
            "actions": {
                "type": "array",
                "description": "Ordered list of typed actions to execute.",
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {
                            "type": "string",
                            "enum": [
                                "read_file",
                                "write_file",
                                "edit_file",
                                "list_dir",
                                "search_text",
                                "git_status",
                                "git_diff",
                                "run_command",
                            ],
                        },
                        "path": {"type": "string"},
                        "start_line": {"type": "integer"},
                        "end_line": {"type": "integer"},
                        "content": {"type": "string"},
                        "overwrite": {"type": "boolean"},
                        "target": {"type": "string"},
                        "replacement": {"type": "string"},
                        "max_entries": {"type": "integer"},
                        "query": {"type": "string"},
                        "case_sensitive": {"type": "boolean"},
                        "max_matches": {"type": "integer"},
                        "short": {"type": "boolean"},
                        "staged": {"type": "boolean"},
                        "program": {
                            "type": "string",
                            "description": "Allowlisted program: python, pytest, uv, git, ruff, node, npm, npx, pip.",
                        },
                        "args": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "timeout_seconds": {"type": "integer"},
                    },
                    "required": ["type"],
                },
            },
        },
        "required": ["actions"],
    },
}


def post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 120) -> dict[str, Any]:
    """Send a JSON POST request using Python stdlib and return parsed JSON."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    host = urllib.parse.urlparse(url).hostname or ""
    opener = (
        urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if host in {"127.0.0.1", "localhost", "::1"}
        else urllib.request.build_opener()
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise ProviderError(f"HTTP {exc.code} from {url}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise ProviderError(f"Network error calling {url}: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise ProviderError(f"Invalid JSON response from {url}: {exc}") from exc


class LLMProvider(ABC):
    """Abstract base class for LLM adapters."""

    name: str
    model: str

    @abstractmethod
    def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
        """Send conversation history and return assistant text and/or tool calls."""
