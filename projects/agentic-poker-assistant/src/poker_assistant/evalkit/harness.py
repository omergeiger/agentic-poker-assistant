"""Eval harness (DESIGN 4.9, ADR-8, ADR-14): runs the golden set through `Agent.ask`, scores it, writes the report.

Two modes. `mocked` drives each item with a `ScriptedLLM` built from `eval/mock_scripts.yaml` (developer-owned, hand
written, never derived from the expected answers); it checks the harness, the gate and the scoring only and its report
is headed "mocked, harness check only". `live` calls the real model: it needs explicit human approval (D11), the key
loader of `secrets.py` (the key is never read here, printed or exported), a cost preflight and a cumulative ledger.

`main` is callable now; the `python -m poker_assistant eval` entry is wired with `__main__.py` in increment 7.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import date as _date
from pathlib import Path
from typing import Callable, Mapping, TextIO

import yaml

from ..agent import Agent, build_agent
from ..budget import BudgetExhausted, append_spend, eval_abort_line, spent_total, usage_cost
from ..config import Config, ConfigError, check_eval_budget, load_config, with_overrides
from ..memory import MemoryStore, file_memory
from ..llm import LLMError, LLMResponse, ScriptedLLM, Usage, text_response, tool_response
from ..secrets import DEFAULT_SECRETS_FILE, NoApiKeyError
from ..session import Session
from ..tools import ToolRegistry
from ..trace import Tracer
from . import scoring

MOCKED_TITLE = "mocked, harness check only"
DEFAULT_SCRIPTS_FILE = "eval/mock_scripts.yaml"
DEFAULT_LIVE_REPORT = "docs/EVAL_REPORT.md"
TOOL_TURN_USAGE = Usage(2400, 60)         # scripted tokens of a tool-use turn
ANSWER_TURN_USAGE = Usage(3000, 250)      # scripted tokens of a final text turn when a script gives no usage


class EvalRefused(RuntimeError):
    """The run must not start (approval, preflight or budget). The message is user-facing."""


class LiveApprovalRequired(EvalRefused):
    pass


class PreflightError(EvalRefused):
    pass


# -- golden set and scripts -----------------------------------------------------------------------------------------

def load_golden(path: Path) -> tuple[list[dict], str]:
    """(items, sha256 of the file). Raises ConfigError for an unreadable or malformed file."""
    try:
        raw = Path(path).read_bytes()
        items = yaml.safe_load(raw)
    except (OSError, yaml.YAMLError) as e:
        raise ConfigError(f"cannot read golden set {path}: {e}") from None
    if not isinstance(items, list) or not all(isinstance(i, dict) and "id" in i for i in items):
        raise ConfigError("golden set must be a list of items with ids")
    return items, hashlib.sha256(raw).hexdigest()


def count_item_asks(items: list[dict]) -> int:
    """Every item is one ask plus one per replayed prior turn."""
    return sum(1 + len(i.get("turns") or []) for i in items)


def load_scripts(path: Path) -> dict[str, list[dict]]:
    """`eval/mock_scripts.yaml`: `{item id: {asks: [{calls: [{tool, args}], draft, repair_draft?, usage?}]}}`.
    One entry per ask of the item, prior turns first."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ConfigError(f"cannot read mock scripts {path}: {e}") from None
    if not isinstance(data, dict):
        raise ConfigError("mock scripts must be a mapping of item id to {asks: [...]}")
    out: dict[str, list[dict]] = {}
    for item_id, body in data.items():
        asks = body.get("asks") if isinstance(body, dict) else None
        if not isinstance(asks, list) or not all(isinstance(a, dict) and isinstance(a.get("draft"), str) for a in asks):
            raise ConfigError(f"mock script {item_id}: needs asks: [{{draft: ...}}, ...]")
        out[str(item_id)] = asks
    return out


def script_responses(asks: list[dict]) -> list[LLMResponse]:
    """The model turns of one item: per ask an optional tool-use turn, the draft, and an optional repaired draft."""
    out: list[LLMResponse] = []
    for a in asks:
        calls = [(c["tool"], c.get("args") or {}) for c in a.get("calls") or []]
        if calls:
            out.append(tool_response(*calls, usage=Usage(**a["tool_usage"]) if a.get("tool_usage") else TOOL_TURN_USAGE))
        usage = Usage(**a["usage"]) if a.get("usage") else ANSWER_TURN_USAGE
        out.append(text_response(a["draft"], usage=usage))
        if a.get("repair_draft"):
            out.append(text_response(a["repair_draft"], usage=usage))
    return out


# -- preflight ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Preflight:
    asks: int
    per_ask_cap_usd: float
    worst_case_usd: float
    abort_line_usd: float
    spent_usd: float
    remaining_usd: float
    live: bool
    warnings: tuple[str, ...] = ()

    def lines(self) -> list[str]:
        out = [f"preflight: {self.asks} asks x ${self.per_ask_cap_usd:.2f} cap = ${self.worst_case_usd:.2f} worst case; "
               f"abort line ${self.abort_line_usd:.2f}"]
        if self.live:
            out.append(f"preflight: cumulative live spend so far ${self.spent_usd:.2f}; remaining ${self.remaining_usd:.2f} "
                       f"of the cumulative cap")
        out += [f"preflight WARNING: {w}" for w in self.warnings]
        return out


def preflight(cfg: Config, asks: int, live: bool, ledger: Path | None = None) -> Preflight:
    """Refuse when asks x per-ask cap exceeds the run cap (4.50) on a first run, or, live with a recorded run, when the
    cumulative cap is used up or the ledger is corrupt (A14-3 lifted the 3 x last-cost rule)."""
    if not live:
        try:
            worst = check_eval_budget(cfg, asks)
        except ConfigError as e:
            raise PreflightError(f"preflight refused: {e}") from None
        return Preflight(asks, cfg.cost_cap_usd, worst, cfg.eval_cost_cap_usd, 0.0, cfg.eval_total_cap_usd, False)
    ledger = Path(ledger or cfg.eval_spend_file)
    try:
        line = eval_abort_line(cfg, ledger)                # raises when the cumulative cap is used up or the ledger is corrupt
        worst = check_eval_budget(cfg, asks, ledger)      # A14-3: no 3 x last-cost rule; abort line and spend guard stay
    except (ConfigError, BudgetExhausted) as e:
        raise PreflightError(f"preflight refused: {e}") from None
    spent = spent_total(ledger)
    remaining = round(cfg.eval_total_cap_usd - spent, 6)
    warnings = ()
    if remaining < worst:
        warnings = (f"remaining ${remaining:.2f} is below the worst case ${worst:.2f}; the run may abort early (BLOCK)",)
    return Preflight(asks, cfg.cost_cap_usd, worst, line, spent, remaining, True, warnings)


# -- the run --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class AskRecord:
    item_id: str
    index: int            # 0 for the first replayed turn (or the question of a single-turn item)
    cost_usd: float
    steps: int
    degraded: bool


@dataclass
class EvalRun:
    mode: str
    date: str
    run_id: str
    model: str
    golden_hash: str
    golden_items: int
    items_run: int
    asks_run: int
    scores: list[scoring.ItemScore]
    summary: scoring.Summary
    preflight: Preflight
    asks: list[AskRecord] = field(default_factory=list)
    cost_usd: float = 0.0
    spent_before_usd: float = 0.0
    aborted: str | None = None
    not_run: list[str] = field(default_factory=list)
    limited: bool = False

    @property
    def live(self) -> bool:
        return self.mode == "live"

    @property
    def gate_eligible(self) -> bool:
        """Only a complete live run can satisfy the Verify gate."""
        return self.live and not self.limited

    @property
    def verdict(self) -> str:
        return "BLOCK" if self.aborted else self.summary.verdict

    @property
    def cumulative_cost_usd(self) -> float:
        return round(self.spent_before_usd + self.cost_usd, 6)


class _AuthWatch:
    """Wraps the LLM so the harness learns of a bad key or a billing / spend-limit error at the first ask and stops
    instead of retrying 54 times. With `cfg` and `ledger` it is also the D12(a) per-call guard: before every model call
    it reads the spend file fresh and refuses the call (hard stop, non-retryable) when recorded spend plus this run's
    own calls plus the call's worst-case cost would pass `eval_total_cap_usd`."""

    def __init__(self, inner, cfg: Config | None = None, ledger: Path | None = None):
        self.inner = inner
        self.cfg, self.ledger = cfg, ledger
        self.auth_failed = False
        self.billing_failed = False
        self.guard_stopped: str | None = None
        self.run_cost = 0.0                      # this run's own calls so far (its ledger line is written at the end)

    def _guard(self) -> None:
        cfg = self.cfg
        if cfg is None or self.ledger is None:
            return
        try:
            recorded = spent_total(self.ledger)                       # read fresh every call, sees other writers
        except BudgetExhausted as e:
            self.guard_stopped = f"cost abort: {e}"
            raise LLMError("budget", self.guard_stopped, False) from None
        worst = cfg.cost_cap_usd                  # one ask is capped at cost_cap_usd, so no call can cost more than that
        if recorded + self.run_cost + worst > cfg.eval_total_cap_usd + 1e-9:
            self.guard_stopped = (f"cost abort: recorded spend ${recorded:.4f} plus this run ${self.run_cost:.4f} plus "
                                  f"worst-case call ${worst:.4f} would pass the ${cfg.eval_total_cap_usd:.2f} total cap")
            raise LLMError("budget", self.guard_stopped, False)

    def create(self, model, system, tools, messages, max_tokens, *args, **kwargs) -> LLMResponse:
        self._guard()
        try:
            resp = self.inner.create(model, system, tools, messages, max_tokens, *args, **kwargs)
        except LLMError as e:
            if e.kind == "auth":
                self.auth_failed = True
            elif e.kind == "billing":
                self.billing_failed = True
            raise
        if self.cfg is not None:
            self.run_cost += usage_cost(self.cfg.price, resp.usage)
        return resp


def item_memory(cfg: Config) -> tuple[MemoryStore, Path]:
    """A fresh, empty memory store in its own temp folder: eval items never share or pollute memory (FR-36, 4.9), and
    the user's real `memory_file` is never opened. The caller removes the returned folder."""
    folder = Path(tempfile.mkdtemp(prefix="psa-eval-memory-"))
    return file_memory(folder / "memory.jsonl", cfg.memory_max_hands), folder


def _trace_facts(agent: Agent, trace_id: str) -> tuple[str | None, int, int, int]:
    """(guard subtype, tokens in, tokens out, latency ms) of one ask from its trace records."""
    subtype, tin, tout, ms = None, 0, 0, 0
    for r in agent.tracer.records:
        if r["trace_id"] != trace_id:
            continue
        if r["type"] == "guardrail":
            subtype = r.get("subtype")
        elif r["type"] == "question_end":
            tin, tout, ms = r["tokens_in"], r["tokens_out"], r["latency_ms"]
    return subtype, tin, tout, ms


def run_eval(cfg: Config, mode: str, *, golden_path: Path | None = None, scripts: Mapping[str, list[dict]] | None = None,
             limit: int | None = None, approved: bool = False, llm=None, tools: ToolRegistry | None = None,
             ledger: Path | None = None, today: str | None = None, run_id: str | None = None,
             abort_line: float | None = None, env: Mapping[str, str] | None = None,
             secrets_file: Path | None = DEFAULT_SECRETS_FILE, log: Callable[[str], None] = lambda s: None) -> EvalRun:
    """Run the golden set (first `limit` items when given). Never raises for a model or tool failure; raises
    `EvalRefused` (approval, preflight, budget) or `NoApiKeyError` (live without a key) before any ask is made.

    `llm` injects the model for live mode (tests); without it live mode builds the Anthropic client from the key loader.
    """
    if mode not in ("mocked", "live"):
        raise ConfigError(f"mode must be mocked or live, not {mode!r}")
    cfg = with_overrides(cfg, live_play_policy="refuse")      # A15: the locked golden set always runs in refuse mode
    live = mode == "live"
    if live and not approved:
        raise LiveApprovalRequired("a live eval spends API credits and needs explicit human approval (D11): "
                                   "ask the human, then re-run with --approve-live")
    items, sha = load_golden(Path(golden_path or cfg.golden_set_file))
    selected = items[:limit] if limit is not None else items
    ledger = Path(ledger or cfg.eval_spend_file)
    pf = preflight(cfg, count_item_asks(selected), live, ledger)
    for line in pf.lines():
        log(line)
    line_usd = pf.abort_line_usd if abort_line is None else abort_line
    registry = tools or ToolRegistry(cfg.tables_dir, cfg.native_bin, cfg.concepts_file, cfg.call_timeout_s)
    watch: _AuthWatch | None = None
    live_agent: Agent | None = None
    if live:
        live_agent = build_agent(cfg, llm=_AuthWatch(llm, cfg, ledger) if llm is not None else None, tools=registry, env=env,
                                 secrets_file=secrets_file)
        if llm is None:
            live_agent.llm = _AuthWatch(live_agent.llm, cfg, ledger)
        watch = live_agent.llm
    else:
        if scripts is None:
            scripts = load_scripts(Path(cfg.root) / DEFAULT_SCRIPTS_FILE)
    when = today or _date.today().isoformat()
    rid = run_id or f"{'live' if live else 'mocked'}-{when}"
    scores: list[scoring.ItemScore] = []
    ask_log: list[AskRecord] = []
    not_run: list[str] = []
    run_cost, aborted = 0.0, None
    spent_before = pf.spent_usd
    mem_dirs: list[Path] = []
    try:
        for n, item in enumerate(selected):
            if aborted:
                not_run.append(item["id"])
                continue
            memory, mem_dir = item_memory(cfg)
            mem_dirs.append(mem_dir)
            if live:
                agent = live_agent
                agent.memory = memory
            else:
                watch = _AuthWatch(ScriptedLLM(script_responses(_item_asks(scripts, item["id"]))))
                agent = Agent(cfg, watch, registry, Tracer(), sleep=lambda s: None, memory=memory)
            session = Session(f"eval-{item['id']}")
            texts = list(item.get("turns") or []) + [item["question"]]
            reply, untraceable, draft_untr, tin, tout, cost, lat, subtype = None, 0, 0, 0, 0, 0.0, [], None
            for k, text in enumerate(texts):
                if live and run_cost + cfg.cost_cap_usd > line_usd + 1e-9:
                    # the next ask could cost up to the per-ask cap: never let a rerun pass the cumulative cap (ADR-15)
                    aborted = (f"cost abort: run cost ${run_cost:.4f} plus the ${cfg.cost_cap_usd:.2f} per-ask cap "
                               f"would pass the ${line_usd:.2f} abort line after {len(ask_log)} asks")
                    break
                reply = agent.ask(session, text)
                subtype, a_in, a_out, ms = _trace_facts(agent, reply.trace_id)
                untraceable += reply.untraceable                  # delivered text: gated (D2)
                draft_untr += reply.draft_untraceable             # first drafts the gate caught: tracked only (A16)
                tin, tout, cost = tin + a_in, tout + a_out, cost + reply.cost_usd
                lat.append(ms)
                run_cost += reply.cost_usd
                ask_log.append(AskRecord(item["id"], k, reply.cost_usd, reply.steps, reply.degraded))
                if watch is not None and watch.auth_failed:
                    aborted = "key invalid: the API rejected the key at the first model call (no retries)"
                elif watch is not None and watch.billing_failed:
                    aborted = ("billing abort: the API refused a call for credit, billing or spend-limit reasons "
                               "(no retries); spend recorded so far is kept")
                elif watch is not None and watch.guard_stopped:
                    aborted = watch.guard_stopped
                elif run_cost > line_usd + 1e-9:
                    aborted = (f"cost abort: run cost ${run_cost:.4f} passed the ${line_usd:.2f} abort line "
                               f"after {len(ask_log)} asks")
                if aborted:
                    break
            if aborted and len([a for a in ask_log if a.item_id == item["id"]]) < len(texts):
                not_run.append(item["id"])
            else:
                obs = scoring.Observation(reply.text, reply.behavior, reply.degraded, reply.degrade_reason, subtype,
                                          untraceable, len(texts), tin, tout, cost, tuple(lat), draft_untr)
                scores.append(scoring.score_item(item, obs))
            agent.end_session(session)                 # post-session flush into the item's temp store, then drop it
            shutil.rmtree(mem_dir, ignore_errors=True)
            log(f"[{n + 1}/{len(selected)}] {item['id']}: " + (f"score {scores[-1].score}" if scores and
                                                              scores[-1].id == item["id"] else "not scored"))
            if aborted:
                log(f"ABORT: {aborted}")
    finally:
        for d in mem_dirs:
            shutil.rmtree(d, ignore_errors=True)
        if live_agent is not None:
            live_agent.memory = None
        if live:                                   # a crash or Ctrl-C still books what was spent (A5, D10)
            append_spend(ledger, rid, when, len(ask_log), round(run_cost, 6))
    total_cost = round(spent_before + run_cost, 6)
    limited = limit is not None and limit < len(items)
    summary = scoring.summarize(scores, live=live, total_cost_usd=total_cost, complete=not limited)
    run = EvalRun(mode, when, rid, cfg.model, sha, len(items), len(scores), len(ask_log), scores, summary, pf, ask_log,
                  round(run_cost, 6), spent_before, aborted, not_run, limited)
    return run


def _item_asks(scripts: Mapping[str, list[dict]] | None, item_id: str) -> list[dict]:
    return list((scripts or {}).get(item_id, []))


# -- report ---------------------------------------------------------------------------------------------------------

def _money(x: float) -> str:
    return f"${x:.4f}"


def render_report(run: EvalRun) -> str:
    """The EVAL_REPORT.md body in the golden-set-rubric format."""
    s = run.summary
    title = "# Eval report" + (f" ({MOCKED_TITLE})" if not run.live else "")
    out = [title, ""]
    if not run.live:
        out += [f"> **{MOCKED_TITLE}.** Scripted model, no API calls. It validates the harness, gate and scoring; it never "
                "satisfies the Verify gate.", ""]
    if run.limited:
        out += [f"> Partial run: the first {run.items_run + len(run.not_run)} of {run.golden_items} items. Not a gate.", ""]
    out += [f"- Date: {run.date}", f"- Model: {run.model}", f"- Run mode: {'live' if run.live else 'mocked'}",
            f"- Run id: {run.run_id}", f"- Golden-set sha256: {run.golden_hash}",
            f"- Items: {run.items_run} scored of {run.golden_items} in the golden set ({run.asks_run} asks)", ""]
    out += ["## Scores", "", "| Category | Points | Max | % |", "|---|---|---|---|"]
    for c in s.categories:
        out.append(f"| {c.name} | {c.points} | {c.max_points} | {c.pct:.1f} |")
    out += [f"| **overall** | {s.points} | {s.max_points} | {s.pct:.1f} |", ""]
    if run.aborted:
        out += [f"## Verdict: BLOCK", "", f"- Run aborted: {run.aborted}", f"- Not run: {', '.join(run.not_run) or 'none'}"]
    elif run.gate_eligible:
        out += [f"## Verdict: {s.verdict}", ""]
    else:
        why = "mocked, harness check only" if not run.live else "partial run"
        out += [f"## Verdict: not a gate ({why}); the conditions below evaluate to {s.verdict}", ""]
    out += [f"- {'ok  ' if c.ok else 'FAIL'} {c.name}: {c.detail}" for c in s.conditions]
    if not run.live:
        out.append("- n/a  live cost <= $5.00 (judged on live runs only)")
    out += ["", "## Failed and partial items", ""]
    if s.failed:
        out += ["| Id | Score | Reason | Owner |", "|---|---|---|---|"]
        for f in s.failed:
            out.append(f"| {f.id} | {f.score} | {'; '.join(f.reasons) or '-'} | {f.owner or '-'} |")
    else:
        out.append("none")
    adj = [x for x in run.scores if x.needs_adjudication]
    out += ["", "## Needs adjudication (poker-domain-expert)", ""]
    out += [f"- {x.id}: {x.needs_adjudication}" for x in adj] or ["none"]
    p95s = s.p95_latency_ms / 1000
    out += ["", "## Totals", "",
            f"- Delivered untraceable numbers (gated, must be 0): {s.untraceable}",
            f"- Draft untraceable numbers (tracked metric, repaired by the gate, not gated): {s.draft_untraceable}",
            f"- Tokens: {s.tokens_in} in, {s.tokens_out} out",
            f"- Cost of this run: {_money(run.cost_usd)} over {run.asks_run} asks "
            f"(preflight worst case {_money(run.preflight.worst_case_usd)}, abort line {_money(run.preflight.abort_line_usd)})"]
    if run.live:
        out.append(f"- Cumulative live spend including this run: {_money(run.cumulative_cost_usd)} of $5.00")
    out += [f"- p95 latency per ask: {p95s:.2f} s", "",
            "## Changes to expected answers", "", "none recorded by the harness (QA and the poker-domain-expert complete this)",
            "", "## Trend vs previous run", "", "none recorded by the harness (QA completes this)", ""]
    return "\n".join(out)


def render_console(run: EvalRun) -> str:
    """Short console summary: per-category table, untraceable count, verdict."""
    s = run.summary
    rows = [f"{'category':<14}{'points':>7}{'max':>5}{'%':>7}"] + \
           [f"{c.name:<14}{c.points:>7}{c.max_points:>5}{c.pct:>7.1f}" for c in s.categories] + \
           [f"{'overall':<14}{s.points:>7}{s.max_points:>5}{s.pct:>7.1f}"]
    head = f"Eval {'live' if run.live else MOCKED_TITLE}: {run.items_run} items, {run.asks_run} asks"
    tail = [f"delivered untraceable numbers: {s.untraceable}", f"draft_untraceable_count: {s.draft_untraceable}", f"cost: {_money(run.cost_usd)}",
            f"verdict: {run.verdict}" + ("" if run.gate_eligible else " (not a gate)")]
    if run.aborted:
        tail.append(f"aborted: {run.aborted}")
    return "\n".join([head, *rows, *tail])


def write_report(run: EvalRun, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(run), encoding="utf-8")
    return path


# -- entry ----------------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None, *, env: Mapping[str, str] | None = None, out: TextIO | None = None,
         cfg: Config | None = None, llm=None, secrets_file: Path | None = DEFAULT_SECRETS_FILE) -> int:
    """`eval --mode mocked|live [--limit N] [--out PATH] [--approve-live]`. Exit 0 when every pass condition holds,
    1 for a BLOCK, 2 when the run was refused (no approval, preflight, no key, bad input)."""
    out = out or sys.stdout
    p = argparse.ArgumentParser(prog="eval", description="Golden-set evaluation of the poker assistant")
    p.add_argument("--mode", choices=("mocked", "live"), default="mocked")
    p.add_argument("--limit", type=int, default=None, help="run only the first N golden items")
    p.add_argument("--out", type=Path, default=None, help=f"report path (live default {DEFAULT_LIVE_REPORT})")
    p.add_argument("--approve-live", action="store_true", help="human approval for a live run (D11)")
    p.add_argument("--scripts", type=Path, default=None, help=f"mocked mode scripts (default {DEFAULT_SCRIPTS_FILE})")
    p.add_argument("--golden", type=Path, default=None)
    args = p.parse_args(argv)

    def say(line: str) -> None:
        print(line, file=out)

    try:
        cfg = cfg or load_config(env)
        if args.limit is not None and args.limit < 1:
            raise ConfigError("--limit must be 1 or more")
        scripts = load_scripts(args.scripts or Path(cfg.root) / DEFAULT_SCRIPTS_FILE) if args.mode == "mocked" else None
        run = run_eval(cfg, args.mode, golden_path=args.golden, scripts=scripts, limit=args.limit,
                       approved=args.approve_live, llm=llm, env=env, secrets_file=secrets_file, log=say)
    except (EvalRefused, ConfigError, NoApiKeyError) as e:
        say(f"eval refused: {e}")
        return 2
    say(render_console(run))
    dest = args.out or (Path(cfg.root) / DEFAULT_LIVE_REPORT if run.live else None)
    if dest is not None:
        say(f"report written: {write_report(run, dest)}")
    return 0 if run.verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
