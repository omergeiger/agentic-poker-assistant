"""Cost and bound accounting for one question (ADR-8) and the cumulative live-eval spend ledger (D10, A5)."""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .config import Config, Price
from .llm import Usage

CHARS_PER_TOKEN = 3.0   # conservative (real text is about 4): the projection must not under-estimate
TYPICAL_OUTPUT_TOKENS = 400   # a normal reply is about 300 output tokens (live run 1: 31739 / 104 calls); max_output_tokens is the hard cap, not the expectation


def usage_cost(price: Price, usage: Usage) -> float:
    """USD for one call from `usage` (input, output, cache reads and 5-minute cache writes)."""
    per = 1e-6
    return per * (usage.input_tokens * price.input_per_mtok
                  + usage.cache_read_tokens * price.input_per_mtok * price.cache_read_mult
                  + usage.cache_creation_tokens * price.input_per_mtok * price.cache_write_mult
                  + usage.output_tokens * price.output_per_mtok)


def estimate_input_tokens(system: str, tools: list[dict], messages: list[dict]) -> int:
    chars = len(system) + len(json.dumps(tools, default=str)) + len(json.dumps(messages, default=str))
    return int(chars / CHARS_PER_TOKEN) + 1


@dataclass
class QuestionBudget:
    """Per-ask limits. `check` returns the degrade reason (step, time, cost, tokens) or None when a call may proceed."""
    cfg: Config
    clock: Callable[[], float] = time.monotonic
    steps: int = 0
    cost_usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    cache_warm: bool = False        # a call of this ask has read or written the prompt cache, so the next one reads it
    started: float = field(init=False)

    def __post_init__(self) -> None:
        self.started = self.clock()

    @property
    def elapsed(self) -> float:
        return self.clock() - self.started

    def projected_call_cost(self, estimated_input_tokens: int, cached_prefix_tokens: int = 0) -> float:
        """Expected cost of the next call: the cached prefix (system prompt and tools) at the cache-read rate once the
        cache is warm, the rest at the input rate, and a typical reply length (never above max_output_tokens)."""
        p = self.cfg.price
        cached = min(cached_prefix_tokens, estimated_input_tokens) if self.cache_warm else 0
        out = min(self.cfg.max_output_tokens, TYPICAL_OUTPUT_TOKENS)
        return 1e-6 * ((estimated_input_tokens - cached) * p.input_per_mtok + cached * p.input_per_mtok * p.cache_read_mult
                       + out * p.output_per_mtok)

    def check(self, estimated_input_tokens: int, cached_prefix_tokens: int = 0) -> str | None:
        c = self.cfg
        if self.steps >= c.max_steps:
            return "step limit"
        if self.elapsed >= c.question_timeout_s:
            return "time limit"
        if self.tokens_in + estimated_input_tokens > c.max_input_tokens_total \
                or self.tokens_out + c.max_output_tokens > c.max_output_tokens_total:
            return "token limit"
        if self.cost_usd + self.projected_call_cost(estimated_input_tokens, cached_prefix_tokens) > c.cost_cap_usd:
            return "cost cap"
        return None

    def record_call(self, usage: Usage) -> float:
        self.steps += 1
        self.tokens_in += usage.input_tokens + usage.cache_read_tokens + usage.cache_creation_tokens
        self.tokens_out += usage.output_tokens
        if usage.cache_read_tokens or usage.cache_creation_tokens:
            self.cache_warm = True
        cost = usage_cost(self.cfg.price, usage)
        self.cost_usd += cost
        return cost

    def over_cap(self) -> bool:
        """Post-call check against actual usage."""
        return self.cost_usd > self.cfg.cost_cap_usd


def spent_total(ledger: Path) -> float:
    """Sum of `cost_usd` over all recorded live-eval runs; 0 when no ledger exists."""
    try:
        lines = Path(ledger).read_text(encoding="utf-8").splitlines()
        costs = [float(json.loads(l)["cost_usd"]) for l in lines if l.strip()]
        if not all(math.isfinite(v) and v >= 0 for v in costs):
            raise ValueError("non-finite or negative cost_usd")
        return round(sum(costs), 6)
    except FileNotFoundError:
        return 0.0
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise BudgetExhausted(f"eval spend ledger {ledger} is corrupt or unreadable ({type(e).__name__}); fix or "
                              f"restore it before a live run (the cumulative cap cannot be checked)") from None


def last_run_cost(ledger: Path) -> float | None:
    """`cost_usd` of the last non-blank ledger line (the previous live run's actual cost); None when there is no
    ledger or no run in it. A corrupt ledger raises `BudgetExhausted` like `spent_total`."""
    spent_total(ledger)            # validates every line, raises on corruption
    try:
        lines = [l for l in Path(ledger).read_text(encoding="utf-8").splitlines() if l.strip()]
    except FileNotFoundError:
        return None
    return float(json.loads(lines[-1])["cost_usd"]) if lines else None


def eval_abort_line(cfg: Config, ledger: Path | None = None) -> float:
    """`min(eval_cost_cap, eval_total_cap - spent so far)`. Raises when nothing is left (the run must not start)."""
    remaining = round(cfg.eval_total_cap_usd - spent_total(ledger or cfg.eval_spend_file), 6)
    if remaining <= 0:
        raise BudgetExhausted(f"live-eval budget used up: ${cfg.eval_total_cap_usd:.2f} cumulative cap reached")
    return min(cfg.eval_cost_cap_usd, remaining)


def append_spend(ledger: Path, run_id: str, date: str, asks: int, cost_usd: float) -> None:
    """One ledger line per live run (no key material)."""
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"run_id": run_id, "date": date, "asks": asks, "cost_usd": round(cost_usd, 6)}) + "\n")


class BudgetExhausted(RuntimeError):
    """The cumulative live-eval budget is spent."""
