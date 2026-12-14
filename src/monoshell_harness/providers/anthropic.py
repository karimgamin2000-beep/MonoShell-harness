"""Anthropic Messages API adapter."""

from __future__ import annotations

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


class AnthropicProvider(LLMProvider):
    """Lightweight adapter for Anthropic /v1/messages REST API."""

    def __init__(
        self,
        model: str = "claude-sonnet-4-20250514",
        api_key: str = "",
        api_base: str = "https://api.anthropic.com/v1",
        max_tokens: int = 4096,
        timeout: int = 120,
    ) -> None:
        self.name = "anthropic"
        self.model = model
        self.api_key = api_key
        self.api_base = api_base.rstrip("/")
        self.max_tokens = max_tokens
        self.timeout = timeout

    def build_payload(self, system_prompt: str, messages: list[Message]) -> dict[str, Any]:
        api_messages: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "user":
                api_messages.append({"role": "user", "content": msg.content})
            elif msg.role == "assistant":
                blocks: list[dict[str, Any]] = []
                if msg.content:
                    blocks.append({"type": "text", "text": msg.content})
                for tc in msg.tool_calls:
                    blocks.append({
                        "type": "tool_use",
                        "id": tc.id,
                        "name": tc.name,
                        "input": tc.arguments,
                    })
                api_messages.append({"role": "assistant", "content": blocks})
            elif msg.role == "tool":
                api_messages.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": msg.tool_call_id or "",
                            "content": msg.content,
                        }
                    ],
                })

        tool_def = {
            "name": MONOSHELL_TOOL_SCHEMA["name"],
            "description": MONOSHELL_TOOL_SCHEMA["description"],
            "input_schema": MONOSHELL_TOOL_SCHEMA["parameters"],
        }
        return {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system_prompt,
            "messages": api_messages,
            "tools": [tool_def],
        }

    def parse_response(self, data: dict[str, Any]) -> ProviderResponse:
        blocks = data.get("content") or []
        text_chunks: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in blocks:
            btype = block.get("type")
            if btype == "text":
                text_chunks.append(block.get("text", ""))
            elif btype == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=str(block.get("id") or "toolu_0"),
                        name=str(block.get("name") or "monoshell"),
                        arguments=block.get("input") or {},
                    )
                )

        usage_raw = data.get("usage") or {}
        usage = UsageStats(
            input_tokens=int(usage_raw.get("input_tokens", 0)),
            output_tokens=int(usage_raw.get("output_tokens", 0)),
            cached_tokens=int(usage_raw.get("cache_read_input_tokens", 0)),
        )
        return ProviderResponse(content="\n".join(text_chunks), tool_calls=tool_calls, usage=usage)

    def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
        if not self.api_key:
            raise ProviderError("ANTHROPIC_API_KEY is required for Anthropic provider")
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }
        payload = self.build_payload(system_prompt, messages)
        data = post_json(f"{self.api_base}/messages", payload, headers, timeout=self.timeout)
        return self.parse_response(data)
