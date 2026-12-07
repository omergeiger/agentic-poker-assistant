"""D12 live-spend guard, proven with mocked models only (zero API calls, no key). Layers: (a) the pre-ask guard against the
cumulative cap, (b) check_eval_budget at the 4.50 line before each run, (c) refusal with zero calls and spend kept on abort,
plus the billing / spend-limit error path as a hard stop with no retries.

The two former xfail defects (per-call spend-file guard, billing hard stop) are fixed and the markers removed."""
import io
import json
import anthropic
import httpx2 as httpx
import pytest

import test_eval_harness as H
from poker_assistant.budget import BudgetExhausted, append_spend, eval_abort_line, spent_total
from poker_assistant.config import ConfigError, check_eval_budget, with_overrides
from poker_assistant.evalkit import harness
from poker_assistant.evalkit.harness import PreflightError, run_eval
from poker_assistant.llm import AnthropicLLM, ScriptedLLM

CFG = H.CFG


def ledger_lines(cfg):
    return [json.loads(ln) for ln in cfg.eval_spend_file.read_text().splitlines()]


def seed(cfg, spent):
    """Earlier spend `spent` in total, the last run costing only 0.01 so the A10 3 x last-cost rule lets the run start."""
    H.seed_ledger(cfg.eval_spend_file, spent)


# -- (a) per-call guard against recorded spend + worst-case cost -------------------------------------------------------

def test_a_defaults_are_the_d12_numbers():
    assert (CFG.eval_total_cap_usd, CFG.eval_cost_cap_usd, CFG.cost_cap_usd) == (5.00, 4.50, 0.08)


@pytest.mark.parametrize("spent", [4.00, 4.90])
def test_a_no_ask_is_made_that_could_push_recorded_plus_run_spend_past_the_total_cap(tmp_path, spent):
    cfg = H.live_cfg(tmp_path)
    seed(cfg, spent)
    run = run_eval(cfg, "live", approved=True, llm=H.heavy_flat_llm(), run_id="r", today="2026-12-07")
    assert run.aborted and run.verdict == "BLOCK"
    assert spent + run.cost_usd <= cfg.eval_total_cap_usd + 1e-9                  # recorded spend + this run never exceeds 5.00
    # the guard stops while one more ask (worst case 0.08) could still cross the cap
    assert spent + run.cost_usd + cfg.cost_cap_usd > cfg.eval_total_cap_usd - 1e-9 or run.asks_run == 0 or not run.not_run


def test_a_remaining_budget_below_one_worst_case_ask_refuses_every_call_hard_stop(tmp_path):
    cfg = H.live_cfg(tmp_path)
    seed(cfg, 4.95)                                                                # 0.05 left < 0.08 worst case of one ask
    llm = ScriptedLLM([])
    run = run_eval(cfg, "live", approved=True, llm=llm, run_id="r", today="2026-12-07")
    assert llm.calls == [] and run.asks_run == 0 and run.cost_usd == 0 and run.verdict == "BLOCK"
    assert run.aborted.startswith("cost abort") and len(run.not_run) == 50
    assert [ln["run_id"] for ln in ledger_lines(cfg)] == ["old0", "old", "r"]


def test_a_guard_is_a_hard_stop_not_a_warning_the_run_cannot_continue_past_it(tmp_path):
    cfg = H.live_cfg(tmp_path)
    seed(cfg, 4.50)
    llm = H.heavy_flat_llm()
    run = run_eval(cfg, "live", approved=True, llm=llm, run_id="r", today="2026-12-07")
    assert run.aborted and run.asks_run < 54 and len(llm.calls) < 54 * 2          # stopped early, not logged-and-continued
    assert run.not_run and set(run.not_run).isdisjoint(s.id for s in run.scores)


def test_a_guard_rereads_the_spend_file_before_each_call(tmp_path):
    cfg = H.live_cfg(tmp_path)
    llm = H.flat_llm()
    real = llm.create
    state = {"n": 0}

    def create(*a, **k):
        state["n"] += 1
        if state["n"] == 3:                                                        # something else books 4.95 mid-run
            append_spend(cfg.eval_spend_file, "other", "2026-12-07", 40, 4.95)
        return real(*a, **k)
    llm.create = create
    run = run_eval(cfg, "live", approved=True, llm=llm, run_id="r", today="2026-12-07")
    assert run.aborted and "cost abort" in run.aborted and state["n"] <= 4


def test_a_live_llm_wrapper_refuses_a_call_that_could_pass_the_total_cap_before_reaching_the_model(tmp_path):
    """The per-call guard lives in the live LLM wrapper (harness._AuthWatch), which the agent calls before every model call."""
    cfg = H.live_cfg(tmp_path)
    seed(cfg, 4.95)                                                                # 0.05 left < 0.08 worst case of one call
    inner = ScriptedLLM([])
    watch = harness._AuthWatch(inner, cfg, cfg.eval_spend_file)
    from poker_assistant.llm import LLMError
    with pytest.raises(LLMError) as ei:
        watch.create("m", "s", [], [], 10, 5.0)
    assert ei.value.kind == "budget" and not ei.value.retryable and inner.calls == []
    assert watch.guard_stopped.startswith("cost abort")


# -- (b) check_eval_budget before each run, abort at 4.50 ----------------------------------------------------------------

def test_b_check_eval_budget_passes_at_the_default_golden_set_and_returns_the_worst_case():
    assert check_eval_budget(CFG) == pytest.approx(54 * 0.08)                      # 4.32 <= 4.50


def test_b_check_eval_budget_aborts_one_ask_over_the_4_50_line():
    assert check_eval_budget(CFG, 56) == pytest.approx(4.48)
    with pytest.raises(ConfigError, match="exceeds the eval cap"):
        check_eval_budget(CFG, 57)                                                 # 4.56 > 4.50
    with pytest.raises(ConfigError):
        check_eval_budget(with_overrides(CFG, cost_cap_usd=0.09), 54)


def test_b_preflight_runs_it_before_every_run_in_both_modes_and_wraps_the_refusal(tmp_path):
    for cfg, mode in ((with_overrides(CFG, cost_cap_usd=0.09), "mocked"),
                      (H.live_cfg(tmp_path, cost_cap_usd=0.09), "live")):
        with pytest.raises(PreflightError, match="exceeds the eval cap"):
            run_eval(cfg, mode, approved=True, llm=ScriptedLLM([]), scripts=H.SCRIPTS)


def test_b_abort_line_is_min_of_4_50_and_what_is_left_of_5_00(tmp_path):
    cfg = H.live_cfg(tmp_path)
    assert eval_abort_line(cfg) == 4.50
    seed(cfg, 3.0)
    assert eval_abort_line(cfg) == 2.0
    seed(cfg, 5.0)
    with pytest.raises(BudgetExhausted):
        eval_abort_line(cfg)


def test_b_the_caps_cannot_be_raised_by_environment_or_cli_flags_in_the_harness(tmp_path):
    out = io.StringIO()
    cfg = H.live_cfg(tmp_path)
    seed(cfg, 5.0)
    code = harness.main(["--mode", "live", "--approve-live"], env={"PSA_EVAL_TOTAL_CAP_USD": "50"}, out=out, cfg=cfg)
    assert code == 2 and "used up" in out.getvalue() and "Traceback" not in out.getvalue()


# -- (c) refused with zero API calls; spend before an abort is kept -------------------------------------------------------

def test_c_run_that_would_cross_the_cap_is_refused_with_zero_calls_and_the_ledger_untouched(tmp_path):
    cfg = H.live_cfg(tmp_path, cost_cap_usd=0.09)                                  # 54 x 0.09 = 4.86 > 4.50
    llm = ScriptedLLM([])
    with pytest.raises(PreflightError):
        run_eval(cfg, "live", approved=True, llm=llm)
    assert llm.calls == [] and not cfg.eval_spend_file.exists()
    cfg2 = H.live_cfg(tmp_path)
    seed(cfg2, 5.0)
    before = cfg2.eval_spend_file.read_text()
    with pytest.raises(PreflightError, match="used up"):
        run_eval(cfg2, "live", approved=True, llm=llm)
    assert llm.calls == [] and cfg2.eval_spend_file.read_text() == before


def test_c_spend_recorded_before_an_abort_is_kept_and_the_aborted_run_is_added(tmp_path):
    cfg = H.live_cfg(tmp_path)
    seed(cfg, 4.00)
    before = cfg.eval_spend_file.read_text()
    run = run_eval(cfg, "live", approved=True, llm=H.heavy_flat_llm(), run_id="r1", today="2026-12-07")
    assert run.aborted and run.cost_usd > 0
    text = cfg.eval_spend_file.read_text()
    assert text.startswith(before)                                                 # earlier spend preserved byte for byte
    assert [ln["run_id"] for ln in ledger_lines(cfg)] == ["old0", "old", "r1"]
    assert spent_total(cfg.eval_spend_file) == pytest.approx(4.00 + run.cost_usd)


def test_c_a_run_aborted_by_a_crash_keeps_its_spend_and_never_edits_earlier_lines(tmp_path):
    cfg = H.live_cfg(tmp_path)
    seed(cfg, 1.0)
    before = cfg.eval_spend_file.read_text()
    llm = H.heavy_flat_llm()
    real, n = llm.create, {"n": 0}

    def boom(*a, **k):
        n["n"] += 1
        if n["n"] > 8:
            raise KeyboardInterrupt
        return real(*a, **k)
    llm.create = boom
    with pytest.raises(KeyboardInterrupt):
        run_eval(cfg, "live", approved=True, llm=llm, run_id="crash", today="2026-12-07")
    lines = ledger_lines(cfg)
    assert cfg.eval_spend_file.read_text().startswith(before) and lines[-1]["run_id"] == "crash" and lines[-1]["cost_usd"] > 0


def test_c_a_corrupt_spend_file_is_a_refusal_with_zero_calls_never_a_silent_reset(tmp_path):
    cfg = H.live_cfg(tmp_path)
    cfg.eval_spend_file.write_text("garbage\n")
    llm = ScriptedLLM([])
    with pytest.raises(PreflightError, match="corrupt"):
        run_eval(cfg, "live", approved=True, llm=llm)
    assert llm.calls == [] and cfg.eval_spend_file.read_text() == "garbage\n"


def test_c_mocked_runs_never_touch_the_spend_file(tmp_path):
    cfg = with_overrides(CFG, eval_spend_file=tmp_path / "spend.jsonl")
    run_eval(cfg, "mocked", scripts=H.SCRIPTS)
    assert not (tmp_path / "spend.jsonl").exists()


# -- billing / spend-limit / credit error path: hard stop, no retries ---------------------------------------------------------

def _status(cls, code, text):
    return cls(text, response=httpx.Response(code, request=httpx.Request("POST", "https://api.invalid")), body=None)


class _Messages:
    def __init__(self, exc):
        self.exc, self.n = exc, 0

    def create(self, **kw):
        self.n += 1
        raise self.exc


class _Client:
    def __init__(self, exc):
        self.messages = _Messages(exc)

    def with_options(self, timeout):
        return self


BILLING = [
    pytest.param(_status(anthropic.BadRequestError, 400, "Your credit balance is too low to access the Anthropic API."), id="400-credit"),
    pytest.param(_status(anthropic.APIStatusError, 402, "billing: payment required"), id="402-billing"),
    pytest.param(_status(anthropic.RateLimitError, 429, "workspace spend limit reached"), id="429-spend-limit"),
]


@pytest.fixture()
def no_real_sleep(monkeypatch):
    """The live path builds its Agent with the default `time.sleep` backoff; make it instant (the retry count is what is checked)."""
    from poker_assistant import agent as agent_mod
    real_init = agent_mod.Agent.__init__

    def init(self, *a, **k):
        k["sleep"] = lambda s: None
        real_init(self, *a, **k)
    monkeypatch.setattr(agent_mod.Agent, "__init__", init)


@pytest.mark.parametrize("exc", BILLING)
def test_billing_or_spend_limit_error_aborts_the_live_run_at_the_first_call_without_retries(tmp_path, no_real_sleep, exc):
    cfg = H.live_cfg(tmp_path)
    client = _Client(exc)
    run = run_eval(cfg, "live", approved=True, llm=AnthropicLLM(client), run_id="bill", today="2026-12-07")
    assert client.messages.n == 1 and run.aborted and run.verdict == "BLOCK" and run.asks_run == 1


def test_a_non_billing_client_error_today_is_not_retried_but_the_run_continues(tmp_path, no_real_sleep):
    """An ordinary 400 is not retried (1 call per ask) and is not a billing error, so the run goes on."""
    cfg = H.live_cfg(tmp_path)
    client = _Client(_status(anthropic.BadRequestError, 400, "invalid request: bad field"))
    run = run_eval(cfg, "live", approved=True, llm=AnthropicLLM(client), run_id="bill", today="2026-12-07")
    assert run.cost_usd == 0 and run.verdict == "BLOCK" and client.messages.n > 1


def test_auth_error_is_a_hard_stop_with_no_retry_and_no_other_key(tmp_path, no_real_sleep):
    cfg = H.live_cfg(tmp_path)
    client = _Client(_status(anthropic.AuthenticationError, 401, "bad key"))
    run = run_eval(cfg, "live", approved=True, llm=AnthropicLLM(client), run_id="auth", today="2026-12-07")
    assert client.messages.n == 1 and run.aborted.startswith("key invalid") and run.asks_run == 1
    assert ledger_lines(cfg)[-1]["cost_usd"] == 0


def test_ordinary_rate_limit_429_stays_retryable_and_billing_kind_is_not_retryable():
    from poker_assistant.llm import _convert_error
    ordinary = _convert_error(_status(anthropic.RateLimitError, 429, "Number of request tokens has exceeded your per-minute rate limit"))
    assert ordinary.kind == "rate_limit" and ordinary.retryable
    for exc in (p.values[0] for p in BILLING):
        e = _convert_error(exc)
        assert e.kind == "billing" and not e.retryable
