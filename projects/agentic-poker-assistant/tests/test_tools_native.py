"""equity_core backed tools: hand_vs_hand, hand_vs_range and the `hvr` subcommand (AC-4)."""
import json
import subprocess
import time

import pytest

from poker_assistant.cards import class_cards
from poker_assistant.native_build import run_native
from poker_assistant.table_spec import DEFAULT_TABLES_DIR, POSITIONS
from poker_assistant.tools import ToolRegistry
from poker_assistant.tools.calc import RANGE_MC_SEED, RANGE_MC_TRIALS


def call_ok(tools, name, **args):
    env = tools.call(name, args)
    assert env["ok"] is True, env
    return env


# ---- native hvr subcommand -----------------------------------------------------------------------

def test_hvr_single_combo_equals_hvh(native_bin):
    hvh = run_native(native_bin, "hvh", "As", "Ks", "Qh", "Qd", "2s", "7s", "9c")
    hvr = run_native(native_bin, "hvr", 1, 1, "As", "Ks", 3, "2s", "7s", "9c", 1, "Qh", "Qd")
    assert hvr["method"] == "exact" and hvr["combos"] == 1
    assert (hvr["win"], hvr["tie"], hvr["lose"], hvr["boards"]) == (hvh["win"], hvh["tie"], hvh["lose"], hvh["boards"])


def test_hvr_sums_combos_and_skips_conflicts(native_bin):
    a = run_native(native_bin, "hvh", "As", "Ks", "Qh", "Qd", "2s", "7s", "9c")
    b = run_native(native_bin, "hvh", "As", "Ks", "Jh", "Jd", "2s", "7s", "9c")
    both = run_native(native_bin, "hvr", 1, 1, "As", "Ks", 3, "2s", "7s", "9c", 4, "Qh", "Qd", "Jh", "Jd",
                      "Ac", "As", "2s", "Jc")
    assert both["combos"] == 2  # the two combos holding As or 2s are dead
    assert both["win"] == a["win"] + b["win"] and both["lose"] == a["lose"] + b["lose"]
    assert both["tie"] == a["tie"] + b["tie"]


def test_hvr_monte_carlo_is_deterministic_and_close_to_exact(native_bin):
    args = ("hvr", 20260101, 200000, "As", "Ks", 0, 1, "Qh", "Qd")
    first, second = run_native(native_bin, *args), run_native(native_bin, *args)
    assert first == second and first["method"] == "monte_carlo" and first["trials"] == 200000
    exact = run_native(native_bin, "hvh", "As", "Ks", "Qh", "Qd")
    exact_eq = (exact["win"] + exact["tie"] / 2) / exact["boards"]
    mc_eq = (first["win"] + first["tie"] / 2) / first["trials"]
    assert abs(mc_eq - exact_eq) < 0.005  # about 4 standard errors at 200k trials
    other_seed = run_native(native_bin, "hvr", 7, 200000, "As", "Ks", 0, 1, "Qh", "Qd")
    assert other_seed != first


def _exact_preflop_equity(native_bin, hero, villain):
    out = run_native(native_bin, "hvh", *hero, *villain)
    return (out["win"] + out["tie"] / 2) / out["boards"]


def test_hvr_three_combo_monte_carlo_matches_exact_average(native_bin):
    """Independent check: each trial draws one combo uniformly, so MC equity = mean of the exact per-combo equities."""
    hero = ("As", "Ks")
    combos = [("Qh", "Qd"), ("9c", "9s"), ("Jh", "Td")]
    exact = sum(_exact_preflop_equity(native_bin, hero, c) for c in combos) / len(combos)
    out = run_native(native_bin, "hvr", 20260101, 200000, *hero, 0, len(combos), *[c for pair in combos for c in pair])
    assert out["method"] == "monte_carlo" and out["combos"] == 3
    mc = (out["win"] + out["tie"] / 2) / out["trials"]
    assert abs(mc - exact) < 0.005


def test_hvr_all_combos_matches_preflop_vs_random_table(native_bin):
    """AsKs against every non-conflicting combo equals the generated preflop_vs_random AKs row within 0.5 pp."""
    import csv
    from itertools import combinations
    from poker_assistant.cards import ALL_CARDS
    hero = ("As", "Ks")
    villains = [c for c in combinations(ALL_CARDS, 2) if not set(c) & set(hero)]
    assert len(villains) == 1225
    out = run_native(native_bin, "hvr", 20260101, 200000, *hero, 0, len(villains), *[c for pair in villains for c in pair])
    assert out["method"] == "monte_carlo" and out["combos"] == 1225
    mc = (out["win"] + out["tie"] / 2) / out["trials"]
    with (DEFAULT_TABLES_DIR / "preflop_vs_random.csv").open(newline="", encoding="utf-8") as fh:
        table = float(next(r for r in csv.DictReader(fh) if r["hand"] == "AKs")["equity"])
    assert abs(mc - table) < 0.005


@pytest.mark.parametrize("args", [
    ("hvr", 1, 1, "As", "Ks", 2, "2s", "7s", 1, "Qh", "Qd"),      # 2-card board
    ("hvr", 1, 1, "As", "As", 0, 1, "Qh", "Qd"),                  # duplicate hero
    ("hvr", 1, 1, "As", "Ks", 0, 1, "As", "Ks"),                  # only conflicting combo, so none possible
    ("hvr", 1, 1, "As", "Ks", 0, 2, "Qh", "Qd"),                  # villain count mismatch
    ("hvr", 1, 0, "As", "Ks", 0, 1, "Qh", "Qd"),                  # zero trials
])
def test_hvr_rejects_bad_arguments(native_bin, args):
    with pytest.raises(RuntimeError):
        run_native(native_bin, *args)


# ---- hand_vs_hand --------------------------------------------------------------------------------

def test_hand_vs_hand_preflop_specific_cards_hand_verified(tools):
    env = call_ok(tools, "hand_vs_hand", hero="AsKs", villain="QhQd")
    r = env["result"]
    assert r["boards"] == 1_712_304 and r["method"] == "exact"
    assert r["win"] == pytest.approx(787966 / 1712304) and r["tie"] == pytest.approx(6732 / 1712304)
    assert r["equity"] == pytest.approx((787966 + 6732 / 2) / 1712304)
    assert env["display"]["equity"] == "46.2%" and env["display"]["boards"] == "1,712,304"
    assert env["source"] == "tool:hand_vs_hand(hero=AsKs,villain=QhQd,board=)"


def test_hand_vs_hand_turn_board_counted_by_hand(tools):
    # hero As Ks, board 2s 7s 9c Td vs QhQd: 9 spades + 3 aces + 3 kings win (pair of kings beats queens), 44 cards left
    env = call_ok(tools, "hand_vs_hand", hero="AsKs", villain="QhQd", board="2s 7s 9c Td")
    assert env["result"]["boards"] == 44
    assert env["result"]["win"] == pytest.approx(15 / 44) and env["result"]["tie"] == 0
    assert env["display"]["win"] == "34.1%" and env["display"]["tie"] == "0.00%"


def test_hand_vs_hand_river_decided_and_tie(tools):
    won = call_ok(tools, "hand_vs_hand", hero="AsKs", villain="QhQd", board="2s 7s 9s Ts 3d")
    assert won["result"]["win"] == 1.0 and won["result"]["boards"] == 1
    tie = call_ok(tools, "hand_vs_hand", hero="2c3d", villain="4c5d", board="AsKsQsJsTs")
    assert tie["result"]["tie"] == 1.0 and tie["result"]["equity"] == 0.5 and tie["display"]["equity"] == "50.0%"


def test_hand_vs_hand_class_vs_class_matches_table_within_1e_4(tools):
    started = time.monotonic()
    env = call_ok(tools, "hand_vs_hand", hero="AKo", villain="QQ")
    elapsed = time.monotonic() - started
    assert abs(env["result"]["equity"] - 0.432423) < 1e-4
    assert env["result"]["suit_pairs"] == 72 and env["result"]["method"] == "exact_suit_averaged"
    assert env["display"]["equity"] == "43.2%" and env["display"]["tie"] == "0.42%"
    assert elapsed < 30, f"class-vs-class took {elapsed:.1f}s, the call timeout is 30s"


def test_hand_vs_hand_same_class_is_a_coin_flip(tools):
    env = call_ok(tools, "hand_vs_hand", hero="AA", villain="AA")
    assert env["result"]["equity"] == pytest.approx(0.5) and env["result"]["suit_pairs"] == 6


def test_hand_vs_hand_class_dominated_matches_table(tools):
    env = call_ok(tools, "hand_vs_hand", hero="AKo", villain="AQo")
    table = tools.call("lookup_headsup_matchup", {"hand_a": "AKo", "hand_b": "AQo"})["rows"][0]
    assert abs(env["result"]["equity"] - table["equity_a"]) < 1e-4


@pytest.mark.parametrize("args", [
    {"hero": "AsKs", "villain": "AsQd"},                         # shared card
    {"hero": "AsKs", "villain": "QhQd", "board": "As 7d 2c"},    # board duplicates hero
    {"hero": "AsKs", "villain": "QhQd", "board": "2s 7s"},       # 2-card board
    {"hero": "AsKs", "villain": "QhQdJc"},                       # 3-card villain
    {"hero": "AKo", "villain": "QhQd"},                          # mixed class and cards
    {"hero": "AKo", "villain": "QQ", "board": "2s 7s 9c"},       # class with board
    {"hero": "AK", "villain": "QQ"},                             # rank pair has no suited/offsuit
    {"hero": "As", "villain": "QhQd"},
    {"hero": "Zz9d", "villain": "QhQd"},
])
def test_hand_vs_hand_invalid_inputs(tools, args):
    env = tools.call("hand_vs_hand", args)
    assert env["ok"] is False and env["error"] == "invalid_input" and env["message"]


def test_hand_vs_hand_missing_binary_is_a_structured_internal_error(tmp_path):
    reg = ToolRegistry(native_bin=tmp_path / "nope")
    env = reg.call("hand_vs_hand", {"hero": "AsKs", "villain": "QhQd"})
    assert env["ok"] is False and env["error"] == "internal" and "build_native" in env["message"]


def test_hand_vs_hand_timeout_is_a_structured_internal_error(native_bin):
    reg = ToolRegistry(native_bin=native_bin, call_timeout_s=0.01)
    env = reg.call("hand_vs_hand", {"hero": "AsKs", "villain": "QhQd"})
    assert env["ok"] is False and env["error"] == "internal" and "timed out" in env["message"]


# ---- hand_vs_range -------------------------------------------------------------------------------

def open_combos(position):
    import csv
    with (DEFAULT_TABLES_DIR / "opening_ranges.csv").open(newline="", encoding="utf-8") as fh:
        classes = [r["hand"] for r in csv.DictReader(fh) if r["position"] == position and r["action"] == "open"]
    return [c for cls in classes for c in class_cards(cls)]


@pytest.mark.parametrize("position", POSITIONS)
def test_hand_vs_range_exact_matches_independent_sum_of_hand_vs_hand(tools, native_bin, position):
    hero, board = ["As", "Ks"], ["2s", "7d", "9c", "Td"]
    wins = ties = losses = used = 0
    for v in open_combos(position):
        if set(v) & set(hero + board):
            continue
        out = run_native(native_bin, "hvh", *hero, *v, *board)
        wins, ties, losses, used = wins + out["win"], ties + out["tie"], losses + out["lose"], used + 1
    env = call_ok(tools, "hand_vs_range", hero="AsKs", position=position, board="2s 7d 9c Td")
    r = env["result"]
    total = wins + ties + losses
    assert r["method"] == "exact" and r["boards"] == total and r["range_combos_possible"] == used
    assert r["win"] == pytest.approx(wins / total) and r["tie"] == pytest.approx(ties / total)
    assert r["equity"] == pytest.approx((wins + ties / 2) / total)
    assert env["display"]["range_label"].startswith("baseline (6-max, 100bb cash,")


def test_hand_vs_range_flop_exact_under_timeout(tools):
    started = time.monotonic()
    env = call_ok(tools, "hand_vs_range", hero="QhQd", position="UTG", board="Ah 7d 2c")
    assert time.monotonic() - started < 30
    assert env["result"]["method"] == "exact" and 0 < env["result"]["equity"] < 1
    assert env["source"] == "tool:hand_vs_range(hero=QhQd,position=UTG,board=Ah7d2c)"


def test_hand_vs_range_preflop_is_fixed_seed_monte_carlo_and_reproducible(tools):
    first = call_ok(tools, "hand_vs_range", hero="AhAd", position="BTN")
    second = call_ok(tools, "hand_vs_range", hero="AhAd", position="BTN")
    assert first["result"] == second["result"] and first["display"] == second["display"]
    r = first["result"]
    assert r["method"] == "monte_carlo" and r["trials"] == RANGE_MC_TRIALS == 200_000 and r["seed"] == RANGE_MC_SEED
    assert 0.75 < r["equity"] < 0.90 and 0 < r["std_error"] < 0.005
    assert first["display"]["trials"] == "200,000"


def test_hand_vs_range_preflop_plausible_for_aks_against_tight_range(tools):
    env = call_ok(tools, "hand_vs_range", hero="AsKs", position="UTG")
    assert 0.55 < env["result"]["equity"] < 0.70  # AKs is a modest favourite against a tight UTG range


@pytest.mark.parametrize("args", [
    {"hero": "AsKs", "position": "BB"}, {"hero": "AsKs", "position": "UTG", "board": "2s 7s"},
    {"hero": "AsKs", "position": "UTG", "board": "As 7d 2c"}, {"hero": "AKs", "position": "UTG"},
    {"hero": "AsKs", "position": "nope"},
])
def test_hand_vs_range_invalid_inputs(tools, args):
    assert tools.call("hand_vs_range", args)["error"] == "invalid_input"
