"""Deterministic calculators with hand-verified values (AC-4) and agreement with the generated tables."""
import csv
from math import comb
from pathlib import Path

import pytest
import yaml

from poker_assistant.table_spec import BET_FRACTIONS, DEFAULT_TABLES_DIR

GOLDEN = Path(__file__).resolve().parent.parent / "eval" / "golden_set.yaml"


def call_ok(tools, name, **args):
    env = tools.call(name, args)
    assert env["ok"] is True, env
    assert env["tool"] == name and env["source"].startswith(f"tool:{name}(")
    assert "result" in env and "display" in env and "inputs" in env
    return env


def test_pot_odds_pot_100_bet_50(tools):
    env = call_ok(tools, "pot_odds", pot=100, bet=50)
    assert env["display"] == {"pot": "100", "bet": "50", "pot_odds_ratio": "3.0:1", "required_equity": "25.0%",
                              "required_equity_label": "required equity 25.0%", "pot_odds_label": "pot odds 3.0:1",
                              "mdf": "66.7%", "bluff_breakeven": "33.3%", "pot_after_bet": "150",
                              "total_pot_after_call": "200", "blinds": {"sb": "0.5bb", "bb": "1bb", "pot_preflop": "1.5bb"}}
    assert env["result"]["pot_after_bet"] == 150 and env["result"]["pot_odds_ratio"] == 3.0
    assert env["source"] == "tool:pot_odds(pot=100,bet=50)"


def test_pot_odds_pot_3_5_bet_1_is_the_wrong_tool_for_bb_defence(tools):
    # SIT-002 note: pot_odds(3.5, 1) gives 18.2%; the right tool is required_equity(3.5, 1) = 22.2%
    assert call_ok(tools, "pot_odds", pot=3.5, bet=1)["display"]["required_equity"] == "18.2%"


def test_required_equity_examples(tools):
    a = call_ok(tools, "required_equity", pot_after_bet=120, call=40)
    assert a["display"]["required_equity"] == "25.0%" and a["display"]["total_pot"] == "160"
    assert a["display"]["pot_after_bet"] == "120" and a["display"]["call"] == "40"
    b = call_ok(tools, "required_equity", pot_after_bet=3.5, call=1)
    assert b["display"]["required_equity"] == "22.2%" and b["display"]["total_pot"] == "4.5"
    assert b["source"] == "tool:required_equity(pot_after_bet=3.5,call=1)"


def test_ev_call(tools):
    # equity 0.4, win 0.4 x 150 = 60, lose 0.6 x 50 = 30, ev +30
    env = call_ok(tools, "ev_call", equity=0.4, pot_after_bet=150, call=50)
    assert env["display"] == {"equity": "40.0%", "pot_after_bet": "150", "call": "50", "win_part": "60",
                              "lose_part": "30", "ev": "30", "blinds": {"sb": "0.5bb", "bb": "1bb", "pot_preflop": "1.5bb"}}
    assert call_ok(tools, "ev_call", equity=0.2, pot_after_bet=150, call=50)["display"]["ev"] == "-10"
    assert tools.call("ev_call", {"equity": 35, "pot_after_bet": 150, "call": 50})["error"] == "invalid_input"


def test_spr(tools):
    env = call_ok(tools, "spr", effective_stack=100, pot=6.5)
    assert env["display"]["spr"] == "15.4" and abs(env["result"]["spr"] - 100 / 6.5) < 1e-12


def test_combos_calculator_hand_verified(tools):
    aa = call_ok(tools, "combos", hand_class="AA")
    assert aa["display"] == {"hand": "AA", "combos": "6", "total_combos": "1,326", "probability": "0.45%",
                              "deck_size": "52"}
    assert aa["result"]["suited_combos"] is None and aa["result"]["probability"] == pytest.approx(6 / 1326)
    ak = call_ok(tools, "combos", hand_class="AK")
    assert (ak["result"]["combos"], ak["result"]["suited_combos"], ak["result"]["offsuit_combos"]) == (16, 4, 12)
    held = call_ok(tools, "combos", hand_class="AK", dead_cards="As")
    assert (held["result"]["combos"], held["result"]["suited_combos"], held["result"]["offsuit_combos"],
            held["result"]["total_combos"]) == (12, 3, 9, 1275)
    two = call_ok(tools, "combos", hand_class="AKs", dead_cards="As Kh")
    assert two["result"]["combos"] == 2 and two["result"]["total_combos"] == 1225


def test_combos_calculator_agrees_with_table_for_every_class_and_rank_held(tools):
    with (DEFAULT_TABLES_DIR / "combos.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        dead = "" if r["dead_cards_case"] == "none" else r["dead_cards_case"][-1] + "s"
        env = call_ok(tools, "combos", hand_class=r["hand"], dead_cards=dead)
        assert env["result"]["combos"] == int(r["combos"]), r
        assert env["result"]["total_combos"] == int(r["total_combos"]), r


@pytest.mark.parametrize("args", [{"hand_class": "AKx"}, {"hand_class": "AA", "dead_cards": "As As"},
                                  {"hand_class": "AA", "dead_cards": "Zz"}, {"hand_class": "AA", "dead_cards": 5}])
def test_combos_invalid(tools, args):
    assert tools.call("combos", args)["error"] == "invalid_input"


def test_draw_prob_flush_draw_matches_table(tools):
    env = call_ok(tools, "draw_prob", outs=9, cards_seen=5, cards_to_come=2)
    assert env["result"]["probability"] == pytest.approx(378 / 1081) and env["display"]["probability"] == "35.0%"
    assert env["display"]["unseen"] == "47"
    one = call_ok(tools, "draw_prob", outs=9, cards_seen=6, cards_to_come=1)
    assert one["result"]["probability"] == pytest.approx(9 / 46) and one["display"]["probability"] == "19.6%"


def test_draw_prob_agrees_with_draw_probs_table(tools):
    with (DEFAULT_TABLES_DIR / "draw_probs.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["draw"] != "backdoor_flush"]
    for r in rows:
        env = call_ok(tools, "draw_prob", outs=int(r["outs"]), cards_seen=52 - int(r["unseen"]),
                      cards_to_come=int(r["cards_to_come"]))
        assert abs(env["result"]["probability"] - float(r["probability"])) < 1e-6, r


def test_draw_prob_matches_hypergeometric_formula(tools):
    env = call_ok(tools, "draw_prob", outs=4, cards_seen=5, cards_to_come=2)
    assert env["result"]["probability"] == pytest.approx(1 - comb(43, 2) / comb(47, 2))


@pytest.mark.parametrize("args", [{"outs": 0, "cards_seen": 5, "cards_to_come": 2},
                                  {"outs": 48, "cards_seen": 5, "cards_to_come": 2},
                                  {"outs": 9, "cards_seen": 1, "cards_to_come": 2},
                                  {"outs": 9, "cards_seen": 5, "cards_to_come": 0},
                                  {"outs": 9, "cards_seen": 5, "cards_to_come": 6},
                                  {"outs": "nine", "cards_seen": 5, "cards_to_come": 2}])
def test_draw_prob_invalid(tools, args):
    assert tools.call("draw_prob", args)["error"] == "invalid_input"


def test_pot_odds_calculator_agrees_with_table_at_the_eight_fractions(tools):
    with (DEFAULT_TABLES_DIR / "pot_odds.csv").open(newline="", encoding="utf-8") as fh:
        table = {r["bet_fraction"]: r for r in csv.DictReader(fh)}
    assert set(table) == set(BET_FRACTIONS)
    for f, r in table.items():
        res = call_ok(tools, "pot_odds", pot=100, bet=float(f) * 100)["result"]
        assert abs(res["pot_odds_ratio"] - float(r["pot_odds_ratio"])) < 1e-6
        assert abs(res["required_equity"] - float(r["required_equity"])) < 1e-6
        assert abs(res["mdf"] - float(r["mdf"])) < 1e-6
        assert abs(res["bluff_breakeven"] - float(r["bluff_breakeven"])) < 1e-6


@pytest.mark.parametrize("name,args", [
    ("pot_odds", {"pot": 0, "bet": 50}), ("pot_odds", {"pot": 100, "bet": -5}), ("pot_odds", {"pot": "abc", "bet": 5}),
    ("pot_odds", {"pot": True, "bet": 5}), ("pot_odds", {"pot": float("nan"), "bet": 5}), ("pot_odds", {"pot": 100}),
    ("pot_odds", {"pot": 100, "bet": 5, "extra": 1}), ("required_equity", {"pot_after_bet": 10, "call": 0}),
    ("spr", {"effective_stack": 100, "pot": 0}),
])
def test_calculators_reject_bad_input_with_structured_error(tools, name, args):
    env = tools.call(name, args)
    assert env["ok"] is False and env["error"] == "invalid_input" and env["message"] and env["tool"] == name


def test_calculator_accepts_numeric_strings(tools):
    assert call_ok(tools, "pot_odds", pot="100", bet="50")["display"]["pot_odds_ratio"] == "3.0:1"


def test_golden_required_equity_item_agrees_with_the_tool(tools):
    golden = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    checked = 0
    for item in golden:
        for need in item.get("required_numbers", []):
            if need["source_table"] == "required_equity":
                env = call_ok(tools, "required_equity", pot_after_bet=3.5, call=1)
                assert abs(env["result"]["required_equity"] * 100 - need["value"]) <= need["tolerance"]
                checked += 1
    assert checked == 1
