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


def test_list_supported_providers_and_config_driven_factory(tmp_path) -> None:
    from monoshell_harness.providers.factory import (
        list_supported_providers,
        load_provider_config,
    )

    supported = list_supported_providers()
    assert {"openai", "openrouter", "groq", "ollama", "gemini", "anthropic"}.issubset(set(supported))

    cfg_path = tmp_path / "providers.json"
    cfg_path.write_text(
        json.dumps(
            {
                "provider": "groq",
                "providers": {
                    "groq": {"model": "llama-3.3-70b-versatile", "api_key": "cfg-groq-key"},
                },
            }
        ),
        encoding="utf-8",
    )
    loaded_cfg = load_provider_config(cfg_path)
    p = create_provider(config=loaded_cfg)
    assert p.name == "groq"
    assert isinstance(p, OpenAICompatProvider)
    assert p.model == "llama-3.3-70b-versatile"
    assert p.api_key == "cfg-groq-key"


def test_post_json_retries_transient_http_errors(monkeypatch) -> None:
    import io
    import urllib.error

    from monoshell_harness.providers import base as base_mod

    attempts = {"count": 0}
    sleeps: list[float] = []

    class FakeResp:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeOpener:
        def open(self, req, timeout=120):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise urllib.error.HTTPError(
                    req.full_url,
                    429,
                    "Too Many Requests",
                    hdrs={"Retry-After": "0.5"},
                    fp=io.BytesIO(b"rate limited"),
                )
            if attempts["count"] == 2:
                raise urllib.error.HTTPError(
                    req.full_url,
                    503,
                    "Service Unavailable",
                    hdrs={},
                    fp=io.BytesIO(b"unavailable"),
                )
            return FakeResp(b'{"ok": true}')

    monkeypatch.setattr(base_mod, "_build_opener", lambda url: FakeOpener())
    monkeypatch.setattr(base_mod.time, "sleep", lambda s: sleeps.append(s))

    result = base_mod.post_json("https://api.example.com/v1/chat", {"a": 1}, {}, max_retries=3, backoff_base=1.0)
    assert result == {"ok": True}
    assert attempts["count"] == 3
    assert sleeps == [0.5, 2.0]


def test_check_connection_handles_status_codes(monkeypatch) -> None:
    import io
    import urllib.error

    from monoshell_harness.providers import base as base_mod

    class FakeResp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class OkOpener:
        def open(self, req, timeout=10):
            return FakeResp()

    monkeypatch.setattr(base_mod, "_build_opener", lambda url: OkOpener())
    ok, msg = base_mod.check_connection("https://api.example.com/v1")
    assert ok is True
    assert "200" in msg

    class AuthErrOpener:
        def open(self, req, timeout=10):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", hdrs={}, fp=io.BytesIO(b""))

    monkeypatch.setattr(base_mod, "_build_opener", lambda url: AuthErrOpener())
    ok, msg = base_mod.check_connection("https://api.example.com/v1")
    assert ok is False
    assert "401" in msg
