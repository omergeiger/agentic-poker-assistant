"""The agent loop (DESIGN 3 and 4.1): plan, then plan-act-observe over the deterministic tools with hard bounds.

Increment 3 scope: loop, tool dispatch, budgets, retry and degrade, trace. The input guardrail and output gate are
increment 4; memory is increment 5/6. `ask` never raises: every failure becomes a labeled, degraded `Reply`.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import router
from .budget import QuestionBudget, estimate_input_tokens
from .config import Config, ConfigError
from .llm import LLM, AnthropicLLM, LLMError, LLMResponse, make_client
from .prompts import build_system_prompt
from .render import render_partial
from .secrets import DEFAULT_SECRETS_FILE, require_api_key
from .session import Session
from .tools import ToolRegistry
from .trace import Tracer, summarize

BACKOFF_S = (1.0, 2.0)
MAX_TOOL_FAILURES = 2
_CONFIDENCE = re.compile(r"\*\*Confidence:\*\*\s*(high|medium|low)", re.IGNORECASE)


@dataclass(frozen=True)
class Reply:
    text: str
    trace_id: str
    behavior: str            # "answer" here; "redirect" and "refuse" come from the guardrail in increment 4
    confidence: str
    cost_usd: float
    degraded: bool
    degrade_reason: str | None = None
    steps: int = 0


class Agent:
    def __init__(self, cfg: Config, llm: LLM, tools: ToolRegistry, tracer: Tracer,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.cfg, self.llm, self.tools, self.tracer = cfg, llm, tools, tracer
        self._clock, self._sleep = clock, sleep
        self._system = build_system_prompt()

    # -- public ---------------------------------------------------------------------------------------------------

    def ask(self, session: Session, text: str, query_type: str = "situation", addendum: str | None = None) -> Reply:
        session.turn_count += 1
        trace_id = f"q-{session.session_id}-{session.turn_count}"
        budget = QuestionBudget(self.cfg, self._clock)
        results: list[dict] = []
        try:
            return self._run(session, text, query_type, addendum, trace_id, budget, results)
        except Exception as e:  # noqa: BLE001 - FR-35: no exception escapes ask
            return self._finish(session, trace_id, budget, results, "internal error", detail=type(e).__name__)

    # -- loop -----------------------------------------------------------------------------------------------------

    def _run(self, session: Session, text: str, query_type: str, addendum: str | None, trace_id: str,
             budget: QuestionBudget, results: list[dict]) -> Reply:
        sid = session.session_id
        self.tracer.record(sid, trace_id, "question_start", text=text, model=self.cfg.model, text_chars=len(text))
        plan = router.plan(query_type)
        self.tracer.record(sid, trace_id, "plan", query_type=plan.query_type, allowed_tools=plan.allowed_tools,
                           order=plan.order)
        content = text if addendum is None else [{"type": "text", "text": text}, {"type": "text", "text": addendum}]
        base = len(session.messages)
        session.messages.append({"role": "user", "content": content})
        failures: dict[str, int] = {}
        retries = 0
        while True:
            offered = [n for n in plan.allowed_tools if failures.get(n, 0) < MAX_TOOL_FAILURES]
            tool_defs = self.tools.definitions(offered)
            reason = budget.check(estimate_input_tokens(self._system, tool_defs, session.messages))
            if reason:
                return self._finish(session, trace_id, budget, results, reason)
            try:
                resp, latency_ms = self._call(session, trace_id, budget, tool_defs, retries)
            except LLMError as e:
                if e.retryable and retries < self.cfg.max_retries:
                    self._sleep(BACKOFF_S[min(retries, len(BACKOFF_S) - 1)])
                    retries += 1
                    self.tracer.record(sid, trace_id, "retry", step=budget.steps, result=f"{e.kind}: {e}")
                    continue
                return self._finish(session, trace_id, budget, results, "model error", detail=str(e),
                                    message=str(e) if not e.retryable else None)
            cost = budget.record_call(resp.usage)
            self.tracer.record(sid, trace_id, "model_call", step=budget.steps, model=self.cfg.model,
                               tokens_in=resp.usage.input_tokens, tokens_out=resp.usage.output_tokens,
                               cache_read=resp.usage.cache_read_tokens, cache_write=resp.usage.cache_creation_tokens,
                               cost_usd=round(cost, 6), latency_ms=latency_ms, stop_reason=resp.stop_reason)
            if resp.stop_reason == "tool_use" and resp.tool_uses:
                session.messages.append({"role": "assistant", "content": resp.content})
                session.messages.append({"role": "user", "content": self._run_tools(
                    session, trace_id, budget, resp, plan.allowed_tools, failures, results)})
                continue
            if resp.stop_reason == "end_turn" and resp.text.strip():
                session.messages.append({"role": "assistant", "content": resp.content})
                return self._answer(session, trace_id, budget, resp.text.strip())
            # truncated (max_tokens), refusal, empty or malformed output: bounded retry, then degrade
            retries += 1
            self.tracer.record(sid, trace_id, "retry", step=budget.steps, result=f"malformed output: {resp.stop_reason}")
            if retries > self.cfg.max_retries:
                del session.messages[base + 1:]
                return self._finish(session, trace_id, budget, results, "model error",
                                    detail=f"unusable output ({resp.stop_reason})")

    def _call(self, session: Session, trace_id: str, budget: QuestionBudget, tool_defs: list[dict],
              retries: int) -> tuple[LLMResponse, int]:
        timeout = max(0.1, min(self.cfg.call_timeout_s, self.cfg.question_timeout_s - budget.elapsed))
        t0 = self._clock()
        resp = self.llm.create(self.cfg.model, self._system, tool_defs, session.messages,
                               self.cfg.max_output_tokens, timeout, self.cfg.thinking_mode, self.cfg.effort)
        return resp, int((self._clock() - t0) * 1000)

    def _run_tools(self, session: Session, trace_id: str, budget: QuestionBudget, resp: LLMResponse,
                   allowed: list[str], failures: dict[str, int], results: list[dict]) -> list[dict]:
        blocks = []
        for use in resp.tool_uses:
            name, args = use["name"], use.get("input") or {}
            t0 = self._clock()
            if name not in allowed:
                result = {"ok": False, "tool": name, "error": "not_allowed", "inputs": args,
                          "message": f"tool {name!r} is not available for this question"}
                self.tracer.record(session.session_id, trace_id, "plan_deviation", step=budget.steps, tool=name, args=args)
            elif failures.get(name, 0) >= MAX_TOOL_FAILURES:
                result = {"ok": False, "tool": name, "error": "disabled", "inputs": args,
                          "message": f"tool {name!r} failed twice and is disabled for this question"}
            else:
                result = self.tools.call(name, args if isinstance(args, dict) else None)
                if not result.get("ok"):
                    failures[name] = failures.get(name, 0) + 1
                else:
                    self._apply_helper(session, name, result)
            if result.get("ok"):
                results.append(result)
            self.tracer.record(session.session_id, trace_id, "tool_call", step=budget.steps, tool=name, args=args,
                               result=("ok " if result.get("ok") else "error ") + summarize(result),
                               latency_ms=int((self._clock() - t0) * 1000))
            blocks.append({"type": "tool_result", "tool_use_id": use["id"], "content": json.dumps(result),
                           "is_error": not result.get("ok")})
        return blocks

    @staticmethod
    def _apply_helper(session: Session, name: str, result: dict) -> None:
        if name == "note_preference":
            session.preferences[result["result"]["key"]] = result["result"]["value"]
        elif name == "update_hand_state":
            session.hand_state.update(result["result"]["hand_state"])

    # -- outcomes -------------------------------------------------------------------------------------------------

    def _answer(self, session: Session, trace_id: str, budget: QuestionBudget, text: str) -> Reply:
        m = _CONFIDENCE.search(text)
        reply = Reply(text, trace_id, "answer", m.group(1).lower() if m else "low", round(budget.cost_usd, 6),
                      False, None, budget.steps)
        self._end(session, trace_id, budget, reply)
        return reply

    def _finish(self, session: Session, trace_id: str, budget: QuestionBudget, results: list[dict], reason: str,
                detail: str = "", message: str | None = None) -> Reply:
        """Degrade path: deterministic partial answer naming the limit; `message` replaces it for auth errors."""
        text = message or render_partial(results, reason)
        self.tracer.record(session.session_id, trace_id, "degrade", step=budget.steps, result=reason, detail=detail)
        if session.messages and session.messages[-1]["role"] == "assistant":
            session.messages.pop()
        if not session.messages or session.messages[-1]["role"] != "user":
            session.messages.append({"role": "user", "content": "(question)"})
        session.messages.append({"role": "assistant", "content": [{"type": "text", "text": text}]})
        reply = Reply(text, trace_id, "answer", "low", round(budget.cost_usd, 6), True, reason, budget.steps)
        self._end(session, trace_id, budget, reply)
        return reply

    def _end(self, session: Session, trace_id: str, budget: QuestionBudget, reply: Reply) -> None:
        self.tracer.record(session.session_id, trace_id, "question_end", step=budget.steps,
                           tokens_in=budget.tokens_in, tokens_out=budget.tokens_out, cost_usd=reply.cost_usd,
                           latency_ms=int(budget.elapsed * 1000), steps=budget.steps, behavior=reply.behavior,
                           degraded=reply.degraded, degrade_reason=reply.degrade_reason)


def build_agent(cfg: Config, llm: LLM | None = None, tools: ToolRegistry | None = None, env=None,
                secrets_file: Path = DEFAULT_SECRETS_FILE) -> Agent:
    """Wire an agent. With an injected `llm` (tests, mocked eval) the key is never read. Live mode loads the key
    (NoApiKeyError with the user-facing message when absent), passes it explicitly to the client and to the tracer's
    redaction, and keeps it nowhere else."""
    secret = None
    if llm is None:
        if cfg.llm_mode != "live":
            raise ConfigError("llm_mode is 'mock': inject a ScriptedLLM")
        secret = require_api_key(env, secrets_file)
        llm = AnthropicLLM(make_client(secret))
    registry = tools or ToolRegistry(cfg.tables_dir, cfg.native_bin, cfg.concepts_file, cfg.call_timeout_s)
    return Agent(cfg, llm, registry, Tracer(cfg.trace_dir, secret))
