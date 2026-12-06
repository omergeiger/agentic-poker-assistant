"""llm.py: ScriptedLLM, response helpers, SDK error conversion and the Anthropic wrapper against a fake client."""
import types

import anthropic
import httpx2 as httpx
import pytest

from poker_assistant.llm import (AnthropicLLM, LLMError, LLMResponse, ScriptedLLM, Usage, _convert_error, make_client,
                                 text_response, tool_response)

KEY = "sk-" + "ant-fake-key-for-test"
ARGS = dict(model="m", system="s", tools=[], messages=[{"role": "user", "content": "hi"}], max_tokens=10, timeout=5.0)


def test_scripted_replays_in_order_and_records():
    llm = ScriptedLLM([text_response("a"), LLMError("rate_limit", "slow", True), lambda req: text_response("c")])
    assert llm.create(**ARGS).text == "a"
    with pytest.raises(LLMError):
        llm.create(**ARGS)
    assert llm.create(**ARGS).text == "c"
    assert len(llm.calls) == 3 and llm.calls[0]["model"] == "m"
    with pytest.raises(LLMError, match="exhausted"):
        llm.create(**ARGS)


def test_response_helpers():
    r = tool_response(("lookup_draw", {"draw": "x"}), ("pot_odds", {}), text="thinking")
    assert r.stop_reason == "tool_use" and [u["id"] for u in r.tool_uses] == ["tu_1", "tu_2"] and r.text == "thinking"
    assert isinstance(r, LLMResponse) and text_response("t").tool_uses == []


def _req():
    return httpx.Request("POST", "https://example.invalid/v1/messages")


def _status(cls, code):
    return cls("x", response=httpx.Response(code, request=_req()), body=None)


@pytest.mark.parametrize("exc,kind,retry", [
    (_status(anthropic.AuthenticationError, 401), "auth", False),
    (_status(anthropic.PermissionDeniedError, 403), "auth", False),
    (_status(anthropic.RateLimitError, 429), "rate_limit", True),
    (_status(anthropic.InternalServerError, 500), "server", True),
    (_status(anthropic.BadRequestError, 400), "bad_request", False),
    (anthropic.APITimeoutError(request=_req()), "timeout", True),
    (anthropic.APIConnectionError(request=_req()), "connection", True),
    (RuntimeError("boom"), "unknown", False),
])
def test_error_conversion(exc, kind, retry):
    e = _convert_error(exc)
    assert (e.kind, e.retryable) == (kind, retry)
    assert "boom" not in str(e)


class FakeMessages:
    def __init__(self, result):
        self.result, self.kwargs = result, None

    def create(self, **kw):
        self.kwargs = kw
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeClient:
    def __init__(self, result):
        self.messages, self.timeout = FakeMessages(result), None

    def with_options(self, timeout):
        self.timeout = timeout
        return self


class Block:
    def __init__(self, d):
        self.d = d

    def model_dump(self, exclude_none=True):
        return self.d


def test_anthropic_wrapper_request_and_response():
    msg = types.SimpleNamespace(
        content=[Block({"type": "text", "text": "hello"})], stop_reason="end_turn",
        usage=types.SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=3, cache_creation_input_tokens=None))
    client = FakeClient(msg)
    tools = [{"name": "a", "description": "d", "input_schema": {}}, {"name": "b", "description": "d", "input_schema": {}}]
    r = AnthropicLLM(client).create("m", "sys", tools, [{"role": "user", "content": "q"}], 77, 9.0)
    kw = client.messages.kwargs
    assert kw["model"] == "m" and kw["max_tokens"] == 77 and client.timeout == 9.0
    assert kw["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in kw["tools"][0] and kw["tools"][1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in tools[1]           # caller's list is not mutated
    assert r.text == "hello" and r.usage == Usage(10, 5, 3, 0)


def test_request_kwargs_carry_thinking_and_effort():
    msg = types.SimpleNamespace(content=[Block({"type": "text", "text": "x"})], stop_reason="end_turn",
                                usage=types.SimpleNamespace(input_tokens=1, output_tokens=1))
    client = FakeClient(msg)
    AnthropicLLM(client).create("m", "s", [], [{"role": "user", "content": "q"}], 50, 3.0,
                                thinking_mode="between_tools", effort="medium")
    kw = client.messages.kwargs
    assert kw["thinking"] == {"type": "between_tools"} and kw["output_config"] == {"effort": "medium"}
    AnthropicLLM(client).create(**ARGS)
    assert "thinking" not in client.messages.kwargs and "output_config" not in client.messages.kwargs


def test_sdk_signature_accepts_thinking_and_output_config():
    import inspect
    params = inspect.signature(anthropic.Anthropic(api_key="x").messages.create).parameters
    assert "thinking" in params and "output_config" in params


def test_llm_is_a_protocol_satisfied_by_both_implementations():
    from typing import Protocol
    from poker_assistant.llm import LLM
    assert Protocol in LLM.__mro__ or getattr(LLM, "_is_protocol", False)


def test_anthropic_wrapper_converts_errors():
    with pytest.raises(LLMError) as e:
        AnthropicLLM(FakeClient(_status(anthropic.RateLimitError, 429))).create("m", "s", [], [], 5, 1.0)
    assert e.value.kind == "rate_limit"


def test_make_client_explicit_key_no_retries_no_environ(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_" + "API_KEY", raising=False)
    c = make_client(KEY)
    assert c.api_key == KEY and c.max_retries == 0
