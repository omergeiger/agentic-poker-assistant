"""Cycle 21 (human A10-A12), mocked only: run-level preflight on the last run's actual cost, pp precision, tightened
card-rank exemptions, tool-side constants replacing the blind and deck-size exemptions. No API call, no key."""
import json
import shutil
from pathlib import Path

import pytest

import test_eval_harness as H
from poker_assistant import gate
from poker_assistant.agent import Agent
from poker_assistant.budget import BudgetExhausted, last_run_cost
from poker_assistant.config import ConfigError, check_eval_budget, load_config, with_overrides
from poker_assistant.evalkit import harness
from poker_assistant.evalkit.harness import PreflightError, run_eval
from poker_assistant.llm import ScriptedLLM, text_response, tool_response
from poker_assistant.prompts import build_system_prompt
from poker_assistant.render import fmt_pp
from poker_assistant.router import Guard
from poker_assistant.session import Session
from poker_assistant.trace import Tracer

CFG = load_config(env={})
SYSTEM = build_system_prompt()
REAL_LEDGER = Path(__file__).resolve().parents[1] / "data" / "eval_spend.jsonl"


def ledger_of(tmp_path, *costs):
    cfg = H.live_cfg(tmp_path)
    cfg.eval_spend_file.write_text("".join(json.dumps({"run_id": f"r{i}", "date": "d", "asks": 54, "cost_usd": c}) + "\n"
                                           for i, c in enumerate(costs)))
    return cfg


def ctx(results=(), user=("What are my odds?",)):
    return gate.GateContext(list(results), list(user), SYSTEM, Guard("situation"), user[-1])


def nums(text):
    return [t.text for t in gate.extract_numbers(text)]


# -- A10 --------------------------------------------------------------------------------------------------------------

def test_a10_second_run_allowed_with_4_39_left(tmp_path):
    cfg = ledger_of(tmp_path, 0.612897)
    assert check_eval_budget(cfg, 54, cfg.eval_spend_file) == pytest.approx(4.32)
    pf = harness.preflight(cfg, 54, live=True)
    assert pf.abort_line_usd == pytest.approx(4.387103) and pf.remaining_usd == pytest.approx(4.387103) and pf.warnings == ()


def test_a14_3_three_x_last_cost_rule_is_lifted(tmp_path):
    """A14-3: remaining 1.60 < 3 x last 0.612897 used to refuse; now the run may start (abort line = remaining)."""
    cfg = ledger_of(tmp_path, 2.787103, 0.612897)          # total 3.40, remaining 1.60
    assert check_eval_budget(cfg, 54, cfg.eval_spend_file) == pytest.approx(4.32)
    pf = harness.preflight(cfg, 54, live=True)
    assert pf.abort_line_usd == pytest.approx(1.60) and pf.remaining_usd == pytest.approx(1.60)
    assert pf.warnings and "may abort early" in pf.warnings[0]


def test_a14_3_boundary_no_longer_depends_on_last_cost(tmp_path):
    for spent in (4.0, 4.01):
        cfg = ledger_of(tmp_path, spent, 0.25)
        assert check_eval_budget(cfg, 54, cfg.eval_spend_file) == pytest.approx(4.32)


def test_a14_3_cap_crossing_run_is_still_refused_with_zero_calls_and_spend_kept(tmp_path):
    cfg = ledger_of(tmp_path, 5.0)                          # cumulative cap used up: refused before any call
    before = cfg.eval_spend_file.read_bytes()
    llm = ScriptedLLM([])
    with pytest.raises(PreflightError, match="used up"):
        run_eval(cfg, "live", approved=True, llm=llm)
    assert llm.calls == [] and cfg.eval_spend_file.read_bytes() == before


def test_a10_first_run_keeps_worst_case_rule(tmp_path):
    cfg = H.live_cfg(tmp_path)
    assert check_eval_budget(cfg, 54, cfg.eval_spend_file) == pytest.approx(4.32)      # no ledger file
    assert check_eval_budget(cfg, 56, cfg.eval_spend_file) == pytest.approx(4.48)
    with pytest.raises(ConfigError, match="exceeds the eval cap"):
        check_eval_budget(cfg, 57, cfg.eval_spend_file)
    cfg.eval_spend_file.write_text("\n\n")                                                # blank ledger: still a first run
    with pytest.raises(ConfigError, match="exceeds the eval cap"):
        check_eval_budget(cfg, 57, cfg.eval_spend_file)


def test_a10_uses_last_line_not_the_mean(tmp_path):
    cfg = ledger_of(tmp_path, 0.30, 0.61)
    assert last_run_cost(cfg.eval_spend_file) == pytest.approx(0.61)
    cfg.eval_spend_file.write_text(cfg.eval_spend_file.read_text() + "\n\n")             # trailing blank lines ignored
    assert last_run_cost(cfg.eval_spend_file) == pytest.approx(0.61)
    cfg = ledger_of(tmp_path, 2.0, 1.0, 0.30)           # remaining 1.70
    assert check_eval_budget(cfg, 54, cfg.eval_spend_file) == pytest.approx(4.32)


def test_a10_corrupt_ledger_refuses_with_zero_calls(tmp_path):
    cfg = H.live_cfg(tmp_path)
    cfg.eval_spend_file.write_text('{"cost_usd": 0.5}\nnot json\n')
    before = cfg.eval_spend_file.read_bytes()
    with pytest.raises(BudgetExhausted):
        check_eval_budget(cfg, 54, cfg.eval_spend_file)
    llm = ScriptedLLM([])
    with pytest.raises(PreflightError, match="corrupt"):
        run_eval(cfg, "live", approved=True, llm=llm)
    assert llm.calls == [] and cfg.eval_spend_file.read_bytes() == before


def test_a10_fixture_ledger_with_pre_run_2_numbers_allows_run_2(tmp_path):
    """Hermetic: a fixture ledger holding only run 1 (actual 0.466393), never the real spend file."""
    cfg = ledger_of(tmp_path, 0.466393)
    before = cfg.eval_spend_file.read_bytes()
    pf = harness.preflight(cfg, 54, live=True)
    assert pf.remaining_usd == pytest.approx(4.533607) and pf.abort_line_usd == pytest.approx(4.5)
    assert pf.remaining_usd == pytest.approx(5.0 - last_run_cost(cfg.eval_spend_file))
    assert cfg.eval_spend_file.read_bytes() == before


def test_a10_per_ask_cap_and_total_cap_unchanged():
    assert (CFG.eval_total_cap_usd, CFG.eval_cost_cap_usd, CFG.cost_cap_usd) == (5.00, 4.50, 0.08)


# -- A11 --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value,shown", [(1.03, "+1.0 pp"), (1.0, "+1.0 pp"), (-1.6, "-1.6 pp"), (-2.6, "-2.6 pp"),
                                         (-0.45, "-0.45 pp"), (0.17, "+0.17 pp"), (0.999, "+1.00 pp"), (0.0, "0.00 pp")])
def test_fmt_pp_both_sides_of_one_point(value, shown):
    assert fmt_pp(value) == shown


def _outs_result(display_pp, raw):
    return {"ok": True, "tool": "lookup_outs_to_equity", "inputs": {}, "source": "table:outs_to_equity#9|flop->river",
            "rows": [{"error_pp": raw}], "display": {"error_pp": display_pp}}


def _verdict(text, results):
    body = f"**Answer:** {text}\n\n**Numbers:**\n- the error - source: `table:outs_to_equity#9|flop->river`\n\n**Assumptions:** none\n\n**Confidence:** high - exact"
    return gate.check(body, ctx(results))


def test_gate_pp_exact_display_passes_and_mismatch_is_a_precision_note():
    res = [_outs_result("+1.0 pp", 1.03)]
    v = _verdict("The rule overshoots by +1.0 pp.", res)
    assert v.status == "pass" and v.precision_notes == []
    v = _verdict("The rule overshoots by 1.03 pp.", res)
    assert v.status == "pass" and any("1.03 pp" in n for n in v.precision_notes)
    res = [_outs_result("-0.45 pp", -0.45)]
    assert _verdict("It undershoots by -0.45 pp.", res).precision_notes == []
    assert _verdict("It undershoots by 0.45 pp.", res).status == "pass"                 # sign-insensitive
    v = _verdict("It undershoots by 0.5 pp.", res)
    assert v.status == "pass" and v.precision_notes
    res = [_outs_result("+0.17 pp", 0.17)]
    assert _verdict("Off by +0.17 pp.", res).precision_notes == []
    assert _verdict("Off by 0.9 pp.", res).status != "pass"                              # a different value is untraceable


# -- A12a -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [("2 or 3 more outs", ["2", "3"]), ("a 5 extra outs", ["5"]),
                                           ("a 5 or a 10 more outs", ["5", "10"]), ("a 5, to 1", ["5", "1"]),
                                           ("a 7 times", ["7"]), ("a 5 or 10 percent", ["5", "10"]),
                                           ("a 9 combos", ["9"])])
def test_a12a_quantity_words_within_two_words_block_the_exemption(text, expected):
    assert nums(text) == expected


@pytest.mark.parametrize("text", ["a 5 or a 10", "a 9 or a 10 kicker", "a 5 and then a bet", "K-7-2", "9 or 10"])
def test_a12a_plain_rank_talk_still_passes(text):
    assert nums(text) == []


# -- A12b -------------------------------------------------------------------------------------------------------------

def pattern_sources():
    return [p.pattern for p in gate._EXEMPT]


def test_a12b_blind_and_deck_exemptions_are_gone_but_the_other_labels_stay():
    joined = "\n".join(pattern_sources())
    assert "0\\.5|1\\.5|1" not in joined and "52" not in joined and "small blind" not in joined
    for text in ("5-card", "7 card", "3-bet", "6-max", "100bb", "NL50", "AKs", "K-7-2"):
        assert nums(text) == []


def test_a12b_calculators_return_blinds_and_deck_size(tools):
    blinds = {"sb": "0.5bb", "bb": "1bb", "pot_preflop": "1.5bb"}
    for name, args in (("pot_odds", {"pot": 100, "bet": 50}), ("required_equity", {"pot_after_bet": 3.5, "call": 1}),
                       ("ev_call", {"equity": 0.4, "pot_after_bet": 150, "call": 50})):
        assert tools.call(name, args)["display"]["blinds"] == blinds
    assert tools.call("combos", {"hand_class": "AA"})["display"]["deck_size"] == "52"
    assert tools.call("draw_prob", {"outs": 9, "cards_seen": 5, "cards_to_come": 2})["display"]["deck_size"] == "52"
    assert tools.call("combos", {"hand_class": "AA"})["display"]["total_combos"] == "1,326"
    assert tools.call("lookup_preflop_vs_random", {"hand": "72o"})["display"]["total_hands"] == "169"
    assert tools.call("lookup_opening_range", {"position": "UTG"})["display"]["total_combos"] == "1,326"


BLIND_TEXT = "SB 0.5bb and BB 1bb, so the pot is 1.5bb."


def test_a12b_blind_text_traces_to_the_tool_result_and_fails_without_it(tools):
    res = [tools.call("required_equity", {"pot_after_bet": 3.5, "call": 1})]
    assert gate.count_untraceable(BLIND_TEXT, ctx(res)) == 0
    other = [tools.call("lookup_draw", {"draw": "flush_draw", "street": "flop->river"})]
    assert gate.count_untraceable(BLIND_TEXT, ctx(other)) == 3
    assert gate.count_untraceable(BLIND_TEXT, ctx([])) == 3


def test_a12b_deck_size_and_counts_trace_only_from_tool_results(tools):
    for res in ([tools.call("combos", {"hand_class": "AA"})],
                [tools.call("draw_prob", {"outs": 9, "cards_seen": 5, "cards_to_come": 2})],
                [tools.call("lookup_combos", {"hand": "AK", "dead_cards_case": "held_A"})]):
        assert gate.count_untraceable("From a 52 cards deck.", ctx(res)) == 0
    assert gate.count_untraceable("From a 52 cards deck.", ctx([])) == 1
    assert gate.count_untraceable("a 52-card deck", ctx([])) == 1
    res = [tools.call("lookup_preflop_vs_random", {"hand": "72o"})]
    assert gate.count_untraceable("one of 169 hands", ctx(res)) == 0 and gate.count_untraceable("one of 169 hands", ctx([])) == 1
    res = [tools.call("lookup_opening_range", {"position": "UTG"})]
    assert gate.count_untraceable("out of 1,326 combos", ctx(res)) == 0 and gate.count_untraceable("out of 1,326 combos", ctx([])) == 1


def _agent(script, tools):
    llm = ScriptedLLM(script)
    return Agent(CFG, llm, tools, Tracer(None), sleep=lambda s: None), llm


def _blind_answer(text):
    return (f"**Answer:** {text}\n\n**Numbers:**\n- Required equity 22.2% - source: `tool:required_equity(pot_after_bet=3.5,call=1)`\n\n"
            "**Assumptions:** standard blinds\n\n**Confidence:** high - exact arithmetic")


def test_a12b_mocked_agent_flow_blind_quote_backed_by_the_tool_passes(tools):
    call = ("required_equity", {"pot_after_bet": 3.5, "call": 1})
    agent, _ = _agent([tool_response(call), text_response(_blind_answer("With the 1.5bb pot, you need 22.2%."))], tools)
    r = agent.ask(Session("s"), "In the BB I face a 2bb raise: what equity do I need to defend? Pot is 3.5 and I call 1.")
    assert r.gate_status == "pass" and r.untraceable == 0 and "1.5bb" in r.text


def test_a12b_mocked_agent_flow_blind_quote_without_a_blinds_result_is_blocked(tools):
    agent, _ = _agent([text_response(_blind_answer("With the 1.5bb pot, you need 22.2%.")),
                       text_response(_blind_answer("With the 1.5bb pot, you need 22.2%."))], tools)
    r = agent.ask(Session("s"), "In the BB I face a 2bb raise: what equity do I need to defend?")
    assert r.draft_untraceable >= 1 and r.gate_status != "pass"


def test_system_prompt_tells_the_agent_to_quote_blinds_only_from_a_tool_result():
    assert "display.blinds" in SYSTEM and "1.5bb" in SYSTEM
