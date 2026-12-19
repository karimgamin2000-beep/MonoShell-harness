"""Base provider abstractions and the single monoshell tool schema."""

from __future__ import annotations

import json
import time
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
                            "description": (
                                "Program explicitly allowlisted in CapabilityPolicy.allowed_programs "
                                "(disabled by default; unconfined interpreters require host opt-in)."
                            ),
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


TRANSIENT_HTTP_STATUS_CODES: frozenset[int] = frozenset({429, 502, 503, 504})


def _build_opener(url: str) -> urllib.request.OpenerDirector:
    """Build a URL opener, bypassing system proxies for localhost endpoints."""
    host = urllib.parse.urlparse(url).hostname or ""
    if host in {"127.0.0.1", "localhost", "::1"}:
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener()


def _retry_delay(exc: urllib.error.HTTPError, attempt: int, backoff_base: float) -> float:
    """Compute exponential-backoff delay, honoring numeric Retry-After when present."""
    retry_after = exc.headers.get("Retry-After") if exc.headers else None
    if retry_after is not None:
        try:
            return min(max(float(retry_after), 0.0), 30.0)
        except ValueError:
            pass
    return backoff_base * (2**attempt)


def post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: int = 120,
    max_retries: int = 3,
    backoff_base: float = 1.0,
) -> dict[str, Any]:
    """Send a JSON POST request with exponential-backoff retries on transient HTTP errors."""
    body = json.dumps(payload).encode("utf-8")
    opener = _build_opener(url)
    retries = max(0, max_retries)

    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code in TRANSIENT_HTTP_STATUS_CODES and attempt < retries:
                time.sleep(_retry_delay(exc, attempt, backoff_base))
                continue
            retry_note = f" after {retries} retries" if exc.code in TRANSIENT_HTTP_STATUS_CODES and retries > 0 else ""
            raise ProviderError(f"HTTP {exc.code} from {url}{retry_note}: {err_body}") from exc
        except urllib.error.URLError as exc:
            raise ProviderError(f"Network error calling {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise ProviderError(f"Request timed out calling {url}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise ProviderError(f"Invalid JSON response from {url}: {exc}") from exc

    raise ProviderError(f"Failed request to {url} after {retries} retries")


def check_connection(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 10,
) -> tuple[bool, str]:
    """Lightweight connectivity check against an HTTP endpoint."""
    opener = _build_opener(url)
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with opener.open(req, timeout=timeout) as resp:
            return True, f"Connected (HTTP {resp.status})"
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            return False, f"Authentication failed (HTTP {exc.code})"
        if exc.code in {404, 405}:
            return True, f"Endpoint reachable (HTTP {exc.code})"
        return False, f"HTTP {exc.code} from {url}"
    except urllib.error.URLError as exc:
        return False, f"Network error calling {url}: {exc.reason}"
    except TimeoutError as exc:
        return False, f"Connection timed out calling {url}: {exc}"


class LLMProvider(ABC):
    """Abstract base class for LLM adapters."""

    name: str
    model: str

    def check_connection(self, timeout: int = 10) -> tuple[bool, str]:
        """Verify basic reachability of this provider's configured endpoint."""
        api_base = getattr(self, "api_base", "")
        if not api_base:
            return True, "No remote endpoint configured"
        headers: dict[str, str] = {}
        api_key = getattr(self, "api_key", "")
        if api_key and getattr(self, "name", "") not in {"gemini", "anthropic"}:
            headers["Authorization"] = f"Bearer {api_key}"
        return check_connection(api_base, headers=headers, timeout=timeout)

    @abstractmethod
    def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
        """Send conversation history and return assistant text and/or tool calls."""
