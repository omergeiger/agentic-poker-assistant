"""Common tool result envelope (DESIGN 4.2, ADR-12): helpers, source tags, error shape, Monte Carlo labelling."""
import json
from fractions import Fraction

import pytest

from poker_assistant.tools.envelope import (ToolInvalidInput, fail, ok, to_fraction, to_int, tool_source)

# ---- to_fraction / to_int ------------------------------------------------------------------------


@pytest.mark.parametrize("value, expected", [
    (3, Fraction(3)), (0.25, Fraction(1, 4)), (0.1, Fraction(1, 10)), ("2.5", Fraction(5, 2)), (" -4 ", Fraction(-4)),
])
def test_to_fraction_accepts_exact_numbers(value, expected):
    assert to_fraction(value, "x") == expected


@pytest.mark.parametrize("value", [True, False, None, float("nan"), float("inf"), float("-inf"), "abc", "1e3", "1,5", "", [1], {}])
def test_to_fraction_rejects_non_numbers(value):
    with pytest.raises(ToolInvalidInput):
        to_fraction(value, "x")


def test_to_fraction_bounds():
    with pytest.raises(ToolInvalidInput, match="greater than 0"):
        to_fraction(0, "pot", positive=True)
    with pytest.raises(ToolInvalidInput, match="at least"):
        to_fraction(-1, "x", minimum=Fraction(0))
    with pytest.raises(ToolInvalidInput, match="at most"):
        to_fraction(2, "equity", maximum=Fraction(1))
    assert to_fraction(1, "equity", minimum=Fraction(0), maximum=Fraction(1)) == 1


@pytest.mark.parametrize("value, expected", [(5, 5), (5.0, 5), ("7", 7), (" 9 ", 9)])
def test_to_int_accepts_whole_numbers(value, expected):
    assert to_int(value, "n", 1, 20) == expected


@pytest.mark.parametrize("value", [True, None, 2.5, "2.5", "-3", "x", [], 0, 21])
def test_to_int_rejects_bad_values_and_out_of_range(value):
    with pytest.raises(ToolInvalidInput):
        to_int(value, "outs", 1, 20)


def test_ok_and_fail_shapes_and_tool_source_format():
    env = ok("t", {"a": 1}, "tool:t(a=1)", {"x": "1"}, result={"x": 1})
    assert list(env) == ["ok", "tool", "inputs", "source", "result", "display"] and env["ok"] is True
    rows = ok("t", {}, "table:t#*", {"rows": []}, rows=[])
    assert "rows" in rows and "result" not in rows
    err = fail("t", "invalid_input", "bad", {"a": 1})
    assert err == {"ok": False, "tool": "t", "error": "invalid_input", "message": "bad", "inputs": {"a": 1}}
    assert fail("t", "not_found", "m", {}, available=["a"])["available"] == ["a"]
    assert tool_source("hand_vs_hand", hero=["As", "Ks"], p=Fraction(1, 4), n=3) == "tool:hand_vs_hand(hero=AsKs,p=0.25,n=3)"

# ---- source tags ---------------------------------------------------------------------------------


def test_table_tools_name_the_table_and_row_key(tools):
    assert tools.call("lookup_preflop_vs_random", {"hand": "AKs"})["source"] == "table:preflop_vs_random#AKs"
    assert tools.call("lookup_pot_odds", {"bet_fraction": 0.5})["source"] == "table:pot_odds#0.5"
    assert tools.call("lookup_draw", {"draw": "flush_draw", "street": "flop->river"})["source"] == (
        "table:draw_probs#flush_draw|flop->river")


def test_multi_row_results_use_star_for_omitted_key_columns(tools):
    env = tools.call("lookup_hand_category", {"context": "5card"})
    assert env["source"] == "table:hand_category_probs#5card|*" and len(env["rows"]) > 1
    assert len(env["display"]["rows"]) == len(env["rows"])
    env = tools.call("lookup_opening_range", {"position": "UTG"})
    assert env["source"] == "table:opening_ranges#UTG|*"


def test_calculators_use_tool_tags_with_arguments_and_concepts_use_concept_tags(tools):
    assert tools.call("pot_odds", {"pot": 100, "bet": 50})["source"].startswith("tool:pot_odds(")
    assert tools.call("spr", {"effective_stack": 90, "pot": 12})["source"].startswith("tool:spr(")
    assert tools.call("concept_note", {"name": "spr"})["source"].startswith("concept:")


def test_headsup_matchup_reports_swapped_and_names_stored_row(tools):
    straight = tools.call("lookup_headsup_matchup", {"hand_a": "AKo", "hand_b": "QQ"})
    swapped = tools.call("lookup_headsup_matchup", {"hand_a": "QQ", "hand_b": "AKo"})
    assert straight["source"] == swapped["source"] and straight["source"].startswith("table:headsup_matchups#")
    assert straight["swapped"] != swapped["swapped"] and isinstance(straight["swapped"], bool)

# ---- error shape ---------------------------------------------------------------------------------


def test_invalid_input_error_shape(tools):
    env = tools.call("pot_odds", {"pot": -5, "bet": 10})
    assert env["ok"] is False and env["error"] == "invalid_input" and env["message"]
    assert env["tool"] == "pot_odds" and env["inputs"] == {"pot": -5, "bet": 10}
    assert not {"result", "rows", "source", "display"} & set(env)
    json.dumps(env)


def test_not_found_lists_available_rows(tools):
    env = tools.call("lookup_headsup_matchup", {"hand_a": "72o", "hand_b": "32o"})
    assert env["ok"] is False and env["error"] == "not_found" and len(env["available"]) == 26
    env = tools.call("no_such_tool", {})
    assert env["error"] == "not_found" and "pot_odds" in env["available"]


def test_bad_argument_names_and_types_are_invalid_input(tools):
    assert tools.call("pot_odds", {"pot": 100, "oops": 1})["error"] == "invalid_input"
    assert tools.call("pot_odds", {"pot": 100})["error"] == "invalid_input"
    assert tools.call("pot_odds", ["x"])["error"] == "invalid_input"


def test_internal_error_when_the_native_helper_is_missing(tmp_path):
    from poker_assistant.tools import ToolRegistry
    broken = ToolRegistry(native_bin=tmp_path / "missing_equity_core")
    env = broken.call("hand_vs_hand", {"hero": "AsKs", "villain": "QhQd"})
    assert env["ok"] is False and env["error"] == "internal" and env["message"]
    assert env["inputs"] == {"hero": "AsKs", "villain": "QhQd"}
    json.dumps(env)

# ---- Monte Carlo labelling (ADR-12) --------------------------------------------------------------


def test_monte_carlo_result_carries_method_trials_seed_and_std_error(tools):
    env = tools.call("hand_vs_range", {"hero": "AsKs", "position": "BTN"})
    r, d = env["result"], env["display"]
    assert r["method"] == d["method"] == "monte_carlo"
    assert r["trials"] == 200_000 and r["seed"] == 20260101
    assert 0 < r["std_error"] < 0.002  # about 0.1 pp
    assert d["std_error"] and d["trials"] == "200,000"
    assert d["std_error"].endswith("%")


def test_exact_results_carry_no_monte_carlo_fields(tools):
    for env in (tools.call("hand_vs_range", {"hero": "AsKs", "position": "BTN", "board": "2s 7d 9c"}),
                tools.call("hand_vs_hand", {"hero": "AsKs", "villain": "QhQd"})):
        assert env["result"]["method"].startswith("exact")
        assert not {"std_error", "seed", "trials"} & set(env["result"])
        assert not {"std_error", "seed", "trials"} & set(env["display"])


def test_table_rows_with_trials_expose_std_error_as_stored(tools):
    env = tools.call("lookup_preflop_vs_random", {"hand": "AKs"})
    row = env["rows"][0]
    assert row["trials"] == 2_000_000 and 0 < row["std_error"] < 0.001
