"""OpenAI-compatible Chat Completions adapter (OpenAI, OpenRouter, Groq, Ollama, LiteLLM)."""

from __future__ import annotations

import json
from typing import Any

from .base import (
    MONOSHELL_TOOL_SCHEMA,
    LLMProvider,
    Message,
    ProviderError,
    ProviderResponse,
    ToolCall,
    UsageStats,
    post_json,
)


class OpenAICompatProvider(LLMProvider):
    """Adapter for any OpenAI Chat Completions compatible endpoint."""

    def __init__(
        self,
        model: str,
        api_key: str = "",
        api_base: str = "https://api.openai.com/v1",
        name: str = "openai-compat",
        timeout: int = 120,
    ) -> None:
        self.name = name
        self.model = model
        self.api_key = api_key
        self.api_base = api_base.rstrip("/")
        self.timeout = timeout

    def build_payload(self, system_prompt: str, messages: list[Message]) -> dict[str, Any]:
        api_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for msg in messages:
            if msg.role == "assistant" and msg.tool_calls:
                api_messages.append({
                    "role": "assistant",
                    "content": msg.content or None,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments),
                            },
                        }
                        for tc in msg.tool_calls
                    ],
                })
            elif msg.role == "tool":
                api_messages.append({
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id or "",
                    "content": msg.content,
                })
            else:
                api_messages.append({"role": msg.role, "content": msg.content})

        return {
            "model": self.model,
            "messages": api_messages,
            "tools": [{"type": "function", "function": MONOSHELL_TOOL_SCHEMA}],
            "tool_choice": "auto",
        }

    def parse_response(self, data: dict[str, Any]) -> ProviderResponse:
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(f"Empty choices in response: {data}")
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        raw_calls = message.get("tool_calls") or []
        tool_calls: list[ToolCall] = []
        for idx, raw_tc in enumerate(raw_calls):
            fn = raw_tc.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            if isinstance(raw_args, str):
                try:
                    parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                except json.JSONDecodeError:
                    parsed_args = {"_raw_error": raw_args}
            elif isinstance(raw_args, dict):
                parsed_args = raw_args
            else:
                parsed_args = {}
            tool_calls.append(
                ToolCall(
                    id=str(raw_tc.get("id") or f"call_{idx}"),
                    name=str(fn.get("name") or "monoshell"),
                    arguments=parsed_args,
                )
            )

        usage_raw = data.get("usage") or {}
        prompt_details = usage_raw.get("prompt_tokens_details") or {}
        usage = UsageStats(
            input_tokens=int(usage_raw.get("prompt_tokens", 0)),
            output_tokens=int(usage_raw.get("completion_tokens", 0)),
            cached_tokens=int(prompt_details.get("cached_tokens", 0)),
        )
        return ProviderResponse(content=content, tool_calls=tool_calls, usage=usage)

    def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = self.build_payload(system_prompt, messages)
        data = post_json(f"{self.api_base}/chat/completions", payload, headers, timeout=self.timeout)
        return self.parse_response(data)
