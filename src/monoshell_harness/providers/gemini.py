"""Google Gemini REST API adapter."""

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


class GeminiProvider(LLMProvider):
    """Lightweight adapter for Google Gemini generateContent REST API."""

    def __init__(
        self,
        model: str = "gemini-2.5-flash",
        api_key: str = "",
        api_base: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout: int = 120,
    ) -> None:
        self.name = "gemini"
        self.model = model
        self.api_key = api_key
        self.api_base = api_base.rstrip("/")
        self.timeout = timeout

    def build_payload(self, system_prompt: str, messages: list[Message]) -> dict[str, Any]:
        contents: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "user":
                contents.append({"role": "user", "parts": [{"text": msg.content}]})
            elif msg.role == "assistant":
                parts: list[dict[str, Any]] = []
                if msg.content:
                    parts.append({"text": msg.content})
                for tc in msg.tool_calls:
                    parts.append({"functionCall": {"name": tc.name, "args": tc.arguments}})
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif msg.role == "tool":
                try:
                    result_obj = json.loads(msg.content)
                except json.JSONDecodeError:
                    result_obj = {"output": msg.content}
                contents.append({
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": msg.name or "monoshell",
                                "response": result_obj if isinstance(result_obj, dict) else {"result": result_obj},
                            }
                        }
                    ],
                })

        return {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "tools": [{"functionDeclarations": [MONOSHELL_TOOL_SCHEMA]}],
        }

    def parse_response(self, data: dict[str, Any]) -> ProviderResponse:
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError(f"Empty candidates in Gemini response: {data}")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text_chunks: list[str] = []
        tool_calls: list[ToolCall] = []
        for idx, part in enumerate(parts):
            if "text" in part:
                text_chunks.append(part["text"])
            if "functionCall" in part:
                fc = part["functionCall"]
                tool_calls.append(
                    ToolCall(
                        id=f"gemini_call_{idx}",
                        name=str(fc.get("name") or "monoshell"),
                        arguments=fc.get("args") or {},
                    )
                )

        usage_raw = data.get("usageMetadata") or {}
        usage = UsageStats(
            input_tokens=int(usage_raw.get("promptTokenCount", 0)),
            output_tokens=int(usage_raw.get("candidatesTokenCount", 0)),
            cached_tokens=int(usage_raw.get("cachedContentTokenCount", 0)),
        )
        return ProviderResponse(content="\n".join(text_chunks), tool_calls=tool_calls, usage=usage)

    def complete(self, system_prompt: str, messages: list[Message]) -> ProviderResponse:
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is required for Gemini provider")
        url = f"{self.api_base}/models/{self.model}:generateContent?key={self.api_key}"
        headers = {"Content-Type": "application/json"}
        payload = self.build_payload(system_prompt, messages)
        data = post_json(url, payload, headers, timeout=self.timeout)
        return self.parse_response(data)
