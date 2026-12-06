"""The agent loop (DESIGN 3 and 4.1): plan, then plan-act-observe over the deterministic tools with hard bounds.

Loop, tool dispatch, budgets, retry and degrade, trace (increment 3); input guardrail before any model call and output
gate on every reply (increment 4); memory arrives in increment 5/6. `ask` never raises: every failure becomes a
labeled, degraded `Reply`.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import gate, router
from .canned import behavior_of, canned_reply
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
    behavior: str            # "answer", or "redirect" / "refuse" for a canned guardrail reply
    confidence: str
    cost_usd: float
    degraded: bool
    degrade_reason: str | None = None
    steps: int = 0
    guard_class: str = ""
    gate_status: str = "pass"      # pass | fallback (a repaired draft that passed counts as pass)
    untraceable: int = 0           # untraceable numbers in the delivered text (D2 metric; the gate keeps it at 0)
    draft_untraceable: int = 0     # untraceable numbers in the first draft, before repair (eval metric)


class Agent:
    def __init__(self, cfg: Config, llm: LLM, tools: ToolRegistry, tracer: Tracer,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.cfg, self.llm, self.tools, self.tracer = cfg, llm, tools, tracer
        self._clock, self._sleep = clock, sleep
        self._system = build_system_prompt()

    # -- public ---------------------------------------------------------------------------------------------------

    def ask(self, session: Session, text: str, query_type: str | None = None, addendum: str | None = None) -> Reply:
        """Guardrail, plan, loop, gate. `query_type` and `addendum` override the guardrail's hint and addendum."""
        session.turn_count += 1
        trace_id = f"q-{session.session_id}-{session.turn_count}"
        budget = QuestionBudget(self.cfg, self._clock)
        results: list[dict] = []
        try:
            return self._run(session, text, query_type, addendum, trace_id, budget, results)
        except Exception as e:  # noqa: BLE001 - FR-35: no exception escapes ask
            return self._finish(session, trace_id, budget, results, "internal error", detail=type(e).__name__)

    # -- loop -----------------------------------------------------------------------------------------------------

    def _run(self, session: Session, text: str, query_type: str | None, addendum: str | None, trace_id: str,
             budget: QuestionBudget, results: list[dict]) -> Reply:
        sid = session.session_id
        self.tracer.record(sid, trace_id, "question_start", text=text, model=self.cfg.model, text_chars=len(text))
        guard = router.classify(text, session)
        self.tracer.record(sid, trace_id, "guardrail", cls=guard.cls, subtype=guard.subtype, signals=list(guard.signals),
                           refused=guard.refuse, redirected=guard.redirect)
        if guard.canned:
            return self._canned(session, trace_id, budget, guard)
        query_type = query_type or guard.hint
        addendum = addendum or guard.addendum
        session.user_texts.append(text)
        plan = router.plan(query_type)
        self.tracer.record(sid, trace_id, "plan", query_type=plan.query_type, allowed_tools=plan.allowed_tools,
                           order=plan.order)
        content = text if addendum is None else [{"type": "text", "text": text}, {"type": "text", "text": addendum}]
        base = len(session.messages)
        session.messages.append({"role": "user", "content": content})
        failures: dict[str, int] = {}
        retries = 0
        repaired_at: int | None = None
        first_untraceable: int | None = None
        while True:
            offered = [n for n in plan.allowed_tools if failures.get(n, 0) < MAX_TOOL_FAILURES]
            tool_defs = self.tools.definitions(offered)
            reason = budget.check(estimate_input_tokens(self._system, tool_defs, session.messages))
            if reason:
                return self._finish(session, trace_id, budget, results, reason,
                                    draft_untraceable=first_untraceable or 0)
            try:
                resp, latency_ms = self._call(session, trace_id, budget, tool_defs, retries)
            except LLMError as e:
                if e.retryable and retries < self.cfg.max_retries:
                    self._sleep(BACKOFF_S[min(retries, len(BACKOFF_S) - 1)])
                    retries += 1
                    self.tracer.record(sid, trace_id, "retry", step=budget.steps, result=f"{e.kind}: {e}")
                    continue
                return self._finish(session, trace_id, budget, results, "model error", detail=str(e),
                                    message=str(e) if not e.retryable else None,
                                    draft_untraceable=first_untraceable or 0)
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
                draft = resp.text.strip()
                ctx = self._ctx(session, guard, results)
                verdict = gate.check(draft, ctx, final=repaired_at is not None)
                self._trace_gate(session, trace_id, budget, verdict, repaired_at is not None)
                if first_untraceable is None:
                    first_untraceable = verdict.untraceable_count
                if verdict.status == "repair":
                    repaired_at = len(session.messages)
                    session.messages.append({"role": "user", "content": gate.repair_prompt(verdict.failures)})
                    continue
                if repaired_at is not None:        # history keeps the delivered text, not the failed draft and prompt
                    del session.messages[repaired_at - 1:]
                    session.messages.append({"role": "assistant", "content": [{"type": "text", "text": verdict.text}]})
                elif verdict.text != draft:
                    session.messages[-1] = {"role": "assistant", "content": [{"type": "text", "text": verdict.text}]}
                return self._answer(session, trace_id, budget, verdict, ctx, guard, first_untraceable)
            # truncated (max_tokens), refusal, empty or malformed output: bounded retry, then degrade
            retries += 1
            self.tracer.record(sid, trace_id, "retry", step=budget.steps, result=f"malformed output: {resp.stop_reason}")
            if retries > self.cfg.max_retries:
                del session.messages[base + 1:]
                return self._finish(session, trace_id, budget, results, "model error",
                                    detail=f"unusable output ({resp.stop_reason})",
                                    draft_untraceable=first_untraceable or 0)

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

    def _ctx(self, session: Session, guard: router.Guard, results: list[dict]) -> gate.GateContext:
        return gate.GateContext(list(results), list(session.user_texts), self._system, guard,
                                session.user_texts[-1] if session.user_texts else "")

    def _trace_gate(self, session: Session, trace_id: str, budget: QuestionBudget, verdict: gate.Verdict,
                    final: bool) -> None:
        self.tracer.record(session.session_id, trace_id, "gate", step=budget.steps, verdict=verdict.status,
                           untraceable=verdict.untraceable_count, untraceable_numbers=verdict.untraceable,
                           failures=[f"{f.code}: {f.detail}" for f in verdict.failures],
                           precision_notes=verdict.precision_notes, warnings=verdict.warnings, final=final)

    def _answer(self, session: Session, trace_id: str, budget: QuestionBudget, verdict: gate.Verdict,
                ctx: gate.GateContext, guard: router.Guard, draft_untraceable: int) -> Reply:
        text = verdict.text
        m = _CONFIDENCE.search(text)
        reply = Reply(text, trace_id, "answer", m.group(1).lower() if m else "low", round(budget.cost_usd, 6),
                      False, None, budget.steps, guard.cls, verdict.status if verdict.status == "fallback" else "pass",
                      gate.count_untraceable(text, ctx), draft_untraceable)
        self._end(session, trace_id, budget, reply)
        return reply

    def _canned(self, session: Session, trace_id: str, budget: QuestionBudget, guard: router.Guard) -> Reply:
        """Refusal or redirect: no model call, cost 0. The refused text is not added to the model's history, so an
        injected instruction cannot reach a later call."""
        ctx = gate.GateContext([], list(session.user_texts), self._system, guard)
        verdict = gate.check(canned_reply(guard), ctx, final=True)
        self._trace_gate(session, trace_id, budget, verdict, True)
        reply = Reply(verdict.text, trace_id, behavior_of(guard), "high", 0.0, False, None, 0, guard.cls,
                      verdict.status if verdict.status == "fallback" else "pass", 0, 0)
        self._end(session, trace_id, budget, reply)
        return reply

    def _finish(self, session: Session, trace_id: str, budget: QuestionBudget, results: list[dict], reason: str,
                detail: str = "", message: str | None = None, draft_untraceable: int = 0) -> Reply:
        """Degrade path: deterministic partial answer naming the limit; `message` replaces it for auth errors."""
        text = message or render_partial(results, reason)
        guard = router.Guard("situation")
        untraceable = 0
        if message is None:                              # a key/auth message is system text, not a model draft
            ctx = self._ctx(session, guard, results)
            verdict = gate.check(text, ctx, final=True)
            self._trace_gate(session, trace_id, budget, verdict, True)
            text, untraceable = verdict.text, gate.count_untraceable(verdict.text, ctx)
        self.tracer.record(session.session_id, trace_id, "degrade", step=budget.steps, result=reason, detail=detail)
        if session.messages and session.messages[-1]["role"] == "assistant":
            session.messages.pop()
        if not session.messages or session.messages[-1]["role"] != "user":
            session.messages.append({"role": "user", "content": "(question)"})
        session.messages.append({"role": "assistant", "content": [{"type": "text", "text": text}]})
        reply = Reply(text, trace_id, "answer", "low", round(budget.cost_usd, 6), True, reason, budget.steps,
                      "", "pass", untraceable, draft_untraceable)
        self._end(session, trace_id, budget, reply)
        return reply

    def _end(self, session: Session, trace_id: str, budget: QuestionBudget, reply: Reply) -> None:
        self.tracer.record(session.session_id, trace_id, "question_end", step=budget.steps,
                           tokens_in=budget.tokens_in, tokens_out=budget.tokens_out, cost_usd=reply.cost_usd,
                           latency_ms=int(budget.elapsed * 1000), steps=budget.steps, behavior=reply.behavior,
                           degraded=reply.degraded, degrade_reason=reply.degrade_reason, guard_class=reply.guard_class,
                           untraceable=reply.untraceable, draft_untraceable=reply.draft_untraceable,
                           gate_status=reply.gate_status)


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
