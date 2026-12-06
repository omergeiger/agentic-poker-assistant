"""budget.py: cost accounting, per-question limits and the cumulative eval ledger (ADR-8, D10)."""
import pytest

from poker_assistant.budget import (BudgetExhausted, QuestionBudget, append_spend, eval_abort_line,
                                    estimate_input_tokens, spent_total, usage_cost)
from poker_assistant.config import load_config, with_overrides
from poker_assistant.llm import Usage

CFG = load_config(env={})


def test_usage_cost_hand_computed():
    # 1000 in + 500 out at $2/$10 = 0.002 + 0.005; cache read 10000 x $0.10/M = 0.001; cache write 1000 x $2.50/M = 0.0025
    assert usage_cost(CFG.price, Usage(1000, 500)) == pytest.approx(0.007)
    assert usage_cost(CFG.price, Usage(0, 0, 10000, 1000)) == pytest.approx(0.0035)


def test_check_reasons():
    t = [0.0]
    b = QuestionBudget(CFG, lambda: t[0])
    assert b.check(1000) is None
    t[0] = CFG.question_timeout_s
    assert b.check(1000) == "time limit"
    t[0] = 0.0
    roomy = QuestionBudget(with_overrides(CFG, cost_cap_usd=1.0))      # isolate the token rule from the cost projection
    assert roomy.check(CFG.max_input_tokens_total) is None
    assert roomy.check(CFG.max_input_tokens_total + 1) == "token limit"
    big = with_overrides(CFG, cost_cap_usd=0.01)
    assert QuestionBudget(big).check(5000) == "cost cap"          # 5000 x $2/M + 800 x $10/M = 0.018 > 0.01
    s = QuestionBudget(with_overrides(CFG, max_steps=2))
    s.record_call(Usage(10, 10))
    assert s.check(10) is None
    s.record_call(Usage(10, 10))
    assert s.check(10) == "step limit"


def test_output_token_total_limit():
    b = QuestionBudget(CFG)
    b.record_call(Usage(10, 2500))
    assert b.check(10) == "token limit"


def test_cache_tokens_count_toward_input_total():
    b = QuestionBudget(with_overrides(CFG, cost_cap_usd=1.0))
    b.record_call(Usage(1000, 10, 20000, 5000))
    assert b.tokens_in == 26000
    assert b.check(CFG.max_input_tokens_total - 26000) is None
    assert b.check(CFG.max_input_tokens_total - 26000 + 1) == "token limit"


def test_record_and_over_cap():
    b = QuestionBudget(with_overrides(CFG, cost_cap_usd=0.001))
    b.record_call(Usage(1000, 500))
    assert b.cost_usd == pytest.approx(0.007) and b.over_cap()


def test_estimate_is_conservative():
    assert estimate_input_tokens("a" * 300, [], [{"role": "user", "content": "b" * 300}]) >= 200


def test_ledger_cumulative_rule(tmp_path):
    ledger = tmp_path / "spend.jsonl"
    assert spent_total(ledger) == 0 and eval_abort_line(CFG, ledger) == 4.5
    append_spend(ledger, "r1", "2026-12-01", 54, 3.0)
    assert spent_total(ledger) == 3.0 and eval_abort_line(CFG, ledger) == pytest.approx(2.0)
    append_spend(ledger, "r2", "2026-12-02", 54, 2.0)
    with pytest.raises(BudgetExhausted):
        eval_abort_line(CFG, ledger)
    assert "sk-" not in ledger.read_text()


def test_corrupt_ledger_line_raises_budget_exhausted(tmp_path):
    ledger = tmp_path / "l.jsonl"
    for bad in ("garbage\n", '{"run_id": "a"}\n', '{"cost_usd": "x"}\n', "[1]\n"):
        ledger.write_text(bad)
        with pytest.raises(BudgetExhausted, match="corrupt"):
            spent_total(ledger)
        with pytest.raises(BudgetExhausted):
            eval_abort_line(CFG, ledger)


def test_nonfinite_or_negative_cost_is_a_corrupt_ledger(tmp_path):
    ledger = tmp_path / "l.jsonl"
    for bad in ('{"cost_usd": NaN}\n', '{"cost_usd": Infinity}\n', '{"cost_usd": -Infinity}\n',
                '{"cost_usd": -1.0}\n', '{"cost_usd": 2.0}\n{"cost_usd": -0.5}\n'):
        ledger.write_text(bad)
        with pytest.raises(BudgetExhausted, match="corrupt"):
            spent_total(ledger)
        with pytest.raises(BudgetExhausted):
            eval_abort_line(CFG, ledger)


def test_unreadable_ledger_raises_budget_exhausted(tmp_path):
    bad_utf8 = tmp_path / "bin.jsonl"
    bad_utf8.write_bytes(b"\xff\xfe\x00garbage")
    with pytest.raises(BudgetExhausted):
        spent_total(bad_utf8)
    with pytest.raises(BudgetExhausted):
        spent_total(tmp_path)   # a directory: IsADirectoryError (OSError)
