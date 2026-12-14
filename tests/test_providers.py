"""Tests for LLM provider payload building and response parsing."""

from __future__ import annotations

import json

from monoshell_harness.providers import (
    AnthropicProvider,
    GeminiProvider,
    Message,
    OpenAICompatProvider,
    ToolCall,
    create_provider,
)


def test_openai_compat_payload_and_response() -> None:
    prov = OpenAICompatProvider(model="gpt-4.1", api_key="k")
    payload = prov.build_payload("sys", [Message(role="user", content="hi")])
    assert payload["model"] == "gpt-4.1"
    assert payload["tools"][0]["function"]["name"] == "monoshell"

    raw = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "function": {
                                "name": "monoshell",
                                "arguments": json.dumps({"actions": [{"type": "list_dir", "path": "."}]}),
                            },
                        }
                    ],
                }
            }
        ],
        "usage": {"prompt_tokens": 50, "completion_tokens": 12, "prompt_tokens_details": {"cached_tokens": 10}},
    }
    resp = prov.parse_response(raw)
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].arguments["actions"][0]["type"] == "list_dir"
    assert resp.usage.cached_tokens == 10


def test_gemini_payload_and_response() -> None:
    prov = GeminiProvider(model="gemini-2.5-flash", api_key="k")
    payload = prov.build_payload(
        "sys",
        [
            Message(role="user", content="hi"),
            Message(role="assistant", content="", tool_calls=[ToolCall(id="c1", name="monoshell", arguments={"actions": []})]),
            Message(role="tool", content="ok", tool_call_id="c1", name="monoshell"),
        ],
    )
    assert payload["tools"][0]["functionDeclarations"][0]["name"] == "monoshell"
    assert len(payload["contents"]) == 3

    raw = {
        "candidates": [
            {"content": {"parts": [{"functionCall": {"name": "monoshell", "args": {"actions": [{"type": "git_status"}]}}}]}}
        ],
        "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 15, "cachedContentTokenCount": 5},
    }
    resp = prov.parse_response(raw)
    assert resp.tool_calls[0].name == "monoshell"
    assert resp.usage.input_tokens == 40


def test_anthropic_payload_and_response() -> None:
    prov = AnthropicProvider(model="claude-sonnet-4-20250514", api_key="k")
    payload = prov.build_payload("sys", [Message(role="user", content="hi")])
    assert payload["tools"][0]["name"] == "monoshell"

    raw = {
        "content": [
            {"type": "text", "text": "Checking files."},
            {"type": "tool_use", "id": "tu_1", "name": "monoshell", "input": {"actions": [{"type": "list_dir"}]}},
        ],
        "usage": {"input_tokens": 30, "output_tokens": 20, "cache_read_input_tokens": 8},
    }
    resp = prov.parse_response(raw)
    assert "Checking files." in resp.content
    assert resp.tool_calls[0].id == "tu_1"
    assert resp.usage.cached_tokens == 8


def test_factory_creates_providers(monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    p = create_provider("openrouter")
    assert p.name == "openrouter"
    assert isinstance(p, OpenAICompatProvider)
