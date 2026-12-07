"""LLM abstraction (DESIGN 4.1): the Anthropic implementation and the scripted mock used by tests.

Content blocks are plain dicts (`{"type": "text", "text": ...}`, `{"type": "tool_use", "id", "name", "input"}`, and
any other block the API returns, kept as is so the history is replayed unchanged).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

import anthropic

from .prompts import DECLINE_CANONICAL, MEMORY_MARKER


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


@dataclass(frozen=True)
class LLMResponse:
    content: list[dict]
    stop_reason: str
    usage: Usage = field(default_factory=Usage)

    @property
    def text(self) -> str:
        return "".join(b.get("text", "") for b in self.content if b.get("type") == "text")

    @property
    def tool_uses(self) -> list[dict]:
        return [b for b in self.content if b.get("type") == "tool_use"]


class LLMError(Exception):
    """An API failure reduced to what the loop needs: a kind, whether retrying can help, a safe message."""

    def __init__(self, kind: str, message: str, retryable: bool, detail: str = ""):
        super().__init__(message)
        self.kind, self.retryable = kind, retryable
        self.detail = detail          # sanitized API error type and message (never headers or a key), for the trace


def make_client(api_key: str) -> anthropic.Anthropic:
    """The key is passed explicitly and only held by the client object; our own retry policy applies (max_retries=0)."""
    return anthropic.Anthropic(api_key=api_key, max_retries=0)


_BILLING_WORDS = re.compile(r"credit balance|insufficient credit|out of credit|credits?\b.*\b(exhaust|low|depleted|insufficient)|"
                            r"billing|spend(ing)? limit|usage limit|payment required|quota exceeded|purchase credits",
                            re.IGNORECASE)


def _is_billing(e: Exception) -> bool:
    """D12 second layer: a credit / billing / spend-limit failure (402, or a 400/429 whose message says so). An ordinary
    rate-limit 429 does not match and stays retryable."""
    if not isinstance(e, anthropic.APIStatusError):
        return False
    if e.status_code == 402:
        return True
    return e.status_code in (400, 403, 429) and bool(_BILLING_WORDS.search(f"{e} {getattr(e, 'body', '') or ''}"))


_KEY_LIKE = re.compile(r"sk-[A-Za-z0-9_-]{8,}")
MAX_DETAIL_CHARS = 400


def sanitize_error_body(e: Exception) -> str:
    """`<error type>: <message>` from an API error body, truncated, with anything key-shaped masked. Headers, the
    request and the client are never read."""
    body = getattr(e, "body", None)
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        text = f"{err.get('type', 'error')}: {err.get('message', '')}"
    else:
        text = str(getattr(e, "message", "") or "")
    return _KEY_LIKE.sub("[redacted]", text.replace("\n", " "))[:MAX_DETAIL_CHARS]


def _convert_error(e: Exception) -> LLMError:
    if _is_billing(e):
        return LLMError("billing", "The Anthropic API refused the call for billing, credit or spend-limit reasons "
                                   "(no retries).", False)
    if isinstance(e, anthropic.AuthenticationError):
        return LLMError("auth", "The Anthropic API rejected the key (bad or missing key).", False)
    if isinstance(e, anthropic.PermissionDeniedError):
        return LLMError("auth", "The Anthropic API key lacks permission for this request.", False)
    if isinstance(e, anthropic.APITimeoutError):
        return LLMError("timeout", "The model call timed out.", True)
    if isinstance(e, anthropic.APIConnectionError):
        return LLMError("connection", "Could not reach the Anthropic API.", True)
    if isinstance(e, anthropic.RateLimitError):
        return LLMError("rate_limit", "The Anthropic API rate limit was hit.", True)
    if isinstance(e, anthropic.APIStatusError):
        if e.status_code >= 500 or e.status_code == 529:
            return LLMError("server", f"The Anthropic API returned status {e.status_code}.", True)
        return LLMError("bad_request", f"The Anthropic API rejected the request (status {e.status_code}).", False,
                        sanitize_error_body(e))
    return LLMError("unknown", f"Unexpected model error: {type(e).__name__}", False)


def sanitize_messages(messages: list[dict]) -> list[dict]:
    """The history as it is replayed to the API (a copy). Assistant text blocks lose surrounding whitespace and empty
    text blocks are dropped (the API rejects an empty text block); an assistant turn left with no block is removed; two
    same-role turns in a row are merged. Tool-use and other blocks are kept unchanged."""
    out: list[dict] = []
    for m in messages:
        content = m.get("content")
        if m.get("role") == "assistant" and isinstance(content, list):
            blocks = []
            for b in content:
                if isinstance(b, dict) and b.get("type") == "text":
                    text = (b.get("text") or "").strip()
                    if text:
                        blocks.append({**b, "text": text})
                else:
                    blocks.append(b)
            if not blocks:
                continue
            m = {**m, "content": blocks}
        if out and out[-1].get("role") == m.get("role"):
            prev = out[-1]["content"]
            prev_blocks = [{"type": "text", "text": prev}] if isinstance(prev, str) else list(prev)
            cur = m["content"]
            cur_blocks = [{"type": "text", "text": cur}] if isinstance(cur, str) else list(cur)
            out[-1] = {**out[-1], "content": prev_blocks + cur_blocks}
        else:
            out.append(m)
    return out


def _system_blocks(system: str) -> list[dict]:
    """The frozen prompt carries the cache breakpoint; the per-session memory block (after MEMORY_MARKER) follows it
    uncached, so a changing preference or hand state never invalidates the cached prefix."""
    frozen, marker, context = system.partition(MEMORY_MARKER)
    blocks = [{"type": "text", "text": frozen, "cache_control": {"type": "ephemeral"}}]
    if marker and context.strip():
        blocks.append({"type": "text", "text": context})
    return blocks


class AnthropicLLM:
    """Wraps `client.messages.create`. The system prompt and the tool list are sent with `cache_control` (ephemeral)."""

    def __init__(self, client: anthropic.Anthropic):
        self._client = client

    def create(self, model: str, system: str, tools: list[dict], messages: list[dict], max_tokens: int,
               timeout: float, thinking_mode: str | None = None, effort: str | None = None) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": model, "max_tokens": max_tokens, "messages": sanitize_messages(messages),
            "system": _system_blocks(system),
        }
        if thinking_mode is not None:
            kwargs["thinking"] = {"type": thinking_mode}
        if effort is not None:
            kwargs["output_config"] = {"effort": effort}
        if tools:
            kwargs["tools"] = [dict(t) for t in tools]
            kwargs["tools"][-1]["cache_control"] = {"type": "ephemeral"}
        try:
            msg = self._client.with_options(timeout=timeout).messages.create(**kwargs)
        except Exception as e:  # noqa: BLE001 - every SDK failure is converted to an LLMError
            raise _convert_error(e) from None
        u = msg.usage
        usage = Usage(u.input_tokens or 0, u.output_tokens or 0, getattr(u, "cache_read_input_tokens", 0) or 0,
                      getattr(u, "cache_creation_input_tokens", 0) or 0)
        return LLMResponse([b.model_dump(exclude_none=True) for b in msg.content], msg.stop_reason or "", usage)


class ScriptedLLM:
    """Replays canned responses in order (tests, mocked eval). An item may be an LLMResponse, an exception to raise,
    or a callable `(request: dict) -> LLMResponse | Exception`. Every request is recorded in `calls`."""

    def __init__(self, script: list[LLMResponse | Exception | Callable[[dict], Any]]):
        self._script = list(script)
        self.calls: list[dict] = []

    def create(self, model: str, system: str, tools: list[dict], messages: list[dict], max_tokens: int,
               timeout: float, thinking_mode: str | None = None, effort: str | None = None) -> LLMResponse:
        self.calls.append({"model": model, "system": system, "tools": tools,
                           "messages": [dict(m) for m in messages], "max_tokens": max_tokens, "timeout": timeout,
                           "thinking_mode": thinking_mode, "effort": effort})
        if not self._script:
            raise LLMError("unknown", "ScriptedLLM script exhausted", False)
        item = self._script.pop(0)
        if callable(item) and not isinstance(item, (LLMResponse, Exception)):
            item = item(self.calls[-1])
        if isinstance(item, Exception):
            raise item
        return item


_REMEMBER = re.compile(r"\bremember (?:that )?i (?:play|prefer) (?P<value>[^.!?\n]{1,60})", re.IGNORECASE)


class MockPolicyLLM:
    """The model behind `PSA_LLM=mock` (DESIGN 9, ADR-13): a deterministic offline policy, no key, no network, no numbers.

    A message of the form "remember that I play <value>" makes it call `note_preference` (key `game`), so the CLI e2e can
    check that memory persists across processes; every other message gets a short, number-free, template-conforming
    answer that also carries the canonical decline phrase, so the output gate passes it. It records `calls` like
    `ScriptedLLM`."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    @staticmethod
    def _last_user_text(messages: list[dict]) -> str:
        for m in reversed(messages):
            if m.get("role") != "user":
                continue
            c = m.get("content")
            if isinstance(c, str):
                return c
            parts = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
            if parts:
                return "\n".join(parts)
        return ""

    @staticmethod
    def _after_tool_result(messages: list[dict]) -> bool:
        last = messages[-1] if messages else {}
        c = last.get("content")
        return last.get("role") == "user" and isinstance(c, list) and any(
            isinstance(b, dict) and b.get("type") == "tool_result" for b in c)

    def create(self, model: str, system: str, tools: list[dict], messages: list[dict], max_tokens: int,
               timeout: float, thinking_mode: str | None = None, effort: str | None = None) -> LLMResponse:
        self.calls.append({"model": model, "system": system, "tools": tools, "messages": [dict(m) for m in messages],
                           "max_tokens": max_tokens, "timeout": timeout, "thinking_mode": thinking_mode, "effort": effort})
        if self._after_tool_result(messages):
            body = "Noted, I will remember that preference for your next sessions."
        else:
            match = _REMEMBER.search(self._last_user_text(messages))
            if match and any(t.get("name") == "note_preference" for t in tools):
                return tool_response(("note_preference", {"key": "game", "value": match.group("value").strip()}))
            body = (f"This is the offline mock model, so it gives no numbers. {DECLINE_CANONICAL} "
                    "Ask again with a live key for a sourced answer.")
        text = (f"**Answer:** {body}\n\n**Assumptions:** Mock mode, no tools consulted.\n\n"
                "**Confidence:** low - offline mock model")
        return text_response(text)


def text_response(text: str, stop_reason: str = "end_turn", usage: Usage | None = None) -> LLMResponse:
    return LLMResponse([{"type": "text", "text": text}], stop_reason, usage or Usage(100, 50))


def tool_response(*calls: tuple[str, dict], text: str = "", usage: Usage | None = None, first_id: int = 1) -> LLMResponse:
    """A `tool_use` turn: one block per `(name, input)`; ids are `tu_<n>`."""
    blocks: list[dict] = [{"type": "text", "text": text}] if text else []
    for i, (name, args) in enumerate(calls, first_id):
        blocks.append({"type": "tool_use", "id": f"tu_{i}", "name": name, "input": args})
    return LLMResponse(blocks, "tool_use", usage or Usage(100, 30))


class LLM(Protocol):
    """Structural type of an LLM (DESIGN 4.1, ADR-13): `AnthropicLLM`, `ScriptedLLM` and any test double."""

    def create(self, model: str, system: str, tools: list[dict], messages: list[dict], max_tokens: int,
               timeout: float, thinking_mode: str | None = None, effort: str | None = None) -> LLMResponse: ...
