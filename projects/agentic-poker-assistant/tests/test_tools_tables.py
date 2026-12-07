"""The eight lookup tools agree with their CSV rows and follow the envelope contract (AC-3)."""
import csv

import pytest

from poker_assistant.table_spec import DEFAULT_TABLES_DIR, HEADERS, KEY_COLUMNS, row_key


def csv_rows(name):
    with (DEFAULT_TABLES_DIR / f"{name}.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def assert_envelope(env, tool):
    assert env["ok"] is True and env["tool"] == tool
    assert isinstance(env["inputs"], dict) and isinstance(env["source"], str) and isinstance(env["display"], dict)
    assert ("rows" in env) != ("result" in env)
    assert env["source"].startswith("table:")


def test_preflop_vs_random_all_169_rows_match_csv(tools):
    for r in csv_rows("preflop_vs_random"):
        env = tools.call("lookup_preflop_vs_random", {"hand": r["hand"]})
        assert_envelope(env, "lookup_preflop_vs_random")
        row = env["rows"][0]
        assert env["source"] == f"table:preflop_vs_random#{r['hand']}"
        assert row["equity"] == float(r["equity"]) and row["win"] == float(r["win"]) and row["tie"] == float(r["tie"])
        assert row["combos"] == int(r["combos"]) and row["rank"] == int(r["rank"])


def test_preflop_vs_random_display_and_normalization(tools):
    env = tools.call("lookup_preflop_vs_random", {"hand": "aa"})
    assert env["display"]["equity"] == "85.2%" and env["display"]["combos"] == "6" and env["display"]["rank"] == "1"
    assert tools.call("lookup_preflop_vs_random", {"hand": "k a o"})["inputs"] == {"hand": "AKo"}


def test_headsup_all_26_rows_both_orders(tools):
    for r in csv_rows("headsup_matchups"):
        env = tools.call("lookup_headsup_matchup", {"hand_a": r["hand_a"], "hand_b": r["hand_b"]})
        assert_envelope(env, "lookup_headsup_matchup")
        assert env["swapped"] is False and env["rows"][0]["equity_a"] == float(r["equity_a"])
        assert env["source"] == f"table:headsup_matchups#{r['hand_a']}|{r['hand_b']}"
        rev = tools.call("lookup_headsup_matchup", {"hand_a": r["hand_b"], "hand_b": r["hand_a"]})
        assert rev["swapped"] is True and rev["source"] == env["source"]
        assert rev["rows"][0]["hand_a"] == r["hand_b"]
        assert rev["rows"][0]["equity_a"] == float(r["equity_b"]) and rev["rows"][0]["equity_b"] == float(r["equity_a"])
        assert rev["rows"][0]["win_a"] == float(r["win_b"]) and rev["rows"][0]["win_b"] == float(r["win_a"])


def test_headsup_aako_values_and_display(tools):
    env = tools.call("lookup_headsup_matchup", {"hand_a": "AKo", "hand_b": "QQ"})
    assert env["display"]["equity_a"] == "43.2%" and env["display"]["equity_b"] == "56.8%"
    assert env["display"]["tie"] == "0.42%"


def test_headsup_not_found_lists_the_26_pairs(tools):
    env = tools.call("lookup_headsup_matchup", {"hand_a": "AKo", "hand_b": "TT"})
    assert env["ok"] is False and env["error"] == "not_found" and len(env["available"]) == 26


def test_hand_category_all_rows_and_whole_context(tools):
    for r in csv_rows("hand_category_probs"):
        env = tools.call("lookup_hand_category", {"context": r["context"], "category": r["category"]})
        assert_envelope(env, "lookup_hand_category")
        assert env["rows"][0]["combos"] == int(r["combos"]) and env["rows"][0]["probability"] == float(r["probability"])
        assert env["source"] == f"table:hand_category_probs#{r['context']}|{r['category']}"
    whole = tools.call("lookup_hand_category", {"context": "7-card"})
    assert len(whole["rows"]) == 9 and whole["source"] == "table:hand_category_probs#7card|*"
    assert len(whole["display"]["rows"]) == 9
    assert sum(r["combos"] for r in whole["rows"]) == 133_784_560


def test_hand_category_flush_display(tools):
    flush5 = tools.call("lookup_hand_category", {"context": "5card", "category": "flush"})
    assert flush5["display"]["combos"] == "5,108" and flush5["display"]["probability"] == "0.20%"
    flush7 = tools.call("lookup_hand_category", {"context": "7card", "category": "Flush"})
    assert flush7["display"]["combos"] == "4,047,644"
    assert tools.call("lookup_hand_category", {"context": "5 card", "category": "full house"})["ok"]


def test_draw_all_25_rows(tools):
    for r in csv_rows("draw_probs"):
        env = tools.call("lookup_draw", {"draw": r["draw"], "street": r["street"]})
        assert_envelope(env, "lookup_draw")
        assert env["rows"][0]["outs"] == int(r["outs"]) and env["rows"][0]["probability"] == float(r["probability"])
        assert env["source"] == f"table:draw_probs#{r['draw']}|{r['street']}"


def test_draw_flush_draw_values_and_aliases(tools):
    env = tools.call("lookup_draw", {"draw": "Flush Draw", "street": "flop to river"})
    assert env["rows"][0]["probability"] == 0.349676 and env["display"]["probability"] == "35.0%"
    assert env["source"] == "table:draw_probs#flush_draw|flop->river"
    assert tools.call("lookup_draw", {"draw": "oesd", "street": "flop-river"})["rows"][0]["probability"] == 0.314524


def test_draw_backdoor_only_flop_to_river(tools):
    assert tools.call("lookup_draw", {"draw": "backdoor_flush", "street": "flop->river"})["display"]["probability"] == "4.2%"
    env = tools.call("lookup_draw", {"draw": "backdoor_flush", "street": "turn->river"})
    assert env["ok"] is False and env["error"] == "not_found" and env["available"] == ["flop->river"]


def test_outs_to_equity_all_40_rows(tools):
    for r in csv_rows("outs_to_equity"):
        env = tools.call("lookup_outs_to_equity", {"outs": int(r["outs"]), "street": r["street"]})
        assert_envelope(env, "lookup_outs_to_equity")
        row = env["rows"][0]
        assert row["exact_probability"] == float(r["exact_probability"]) and row["error_pp"] == float(r["error_pp"])
        assert env["source"] == f"table:outs_to_equity#{r['outs']}|{r['street']}"


def test_outs_to_equity_nine_outs(tools):
    env = tools.call("lookup_outs_to_equity", {"outs": 9, "street": "flop->river"})
    assert env["display"] == {"outs": "9", "street": "flop->river", "exact_probability": "35.0%",
                              "rule_of_2_4": "36.0%", "error_pp": "+1.0 pp"}


@pytest.mark.parametrize("outs", [0, 21, -1, 2.5, "x", None, True])
def test_outs_to_equity_invalid_outs(tools, outs):
    env = tools.call("lookup_outs_to_equity", {"outs": outs, "street": "flop->river"})
    assert env["ok"] is False and env["error"] == "invalid_input"


def test_pot_odds_all_8_rows(tools):
    for r in csv_rows("pot_odds"):
        env = tools.call("lookup_pot_odds", {"bet_fraction": float(r["bet_fraction"])})
        assert_envelope(env, "lookup_pot_odds")
        assert env["rows"][0]["required_equity"] == float(r["required_equity"])
        assert env["source"] == f"table:pot_odds#{r['bet_fraction']}"
        assert tools.call("lookup_pot_odds", {"bet_fraction": r["bet_fraction"]})["source"] == env["source"]


def test_pot_odds_half_pot_display_and_not_found(tools):
    env = tools.call("lookup_pot_odds", {"bet_fraction": 0.5})
    assert env["display"] == {"bet_fraction": "0.5", "bet_size": "50% of the pot", "pot_odds_ratio": "3.0:1", "required_equity": "25.0%",
                              "mdf": "66.7%", "bluff_breakeven": "33.3%"}
    assert tools.call("lookup_pot_odds", {"bet_fraction": 1.0})["source"] == "table:pot_odds#1"
    miss = tools.call("lookup_pot_odds", {"bet_fraction": 0.4})
    assert miss["error"] == "not_found" and len(miss["available"]) == 8
    assert tools.call("lookup_pot_odds", {"bet_fraction": "half"})["error"] == "invalid_input"


@pytest.mark.parametrize("position", ["UTG", "HJ", "CO", "BTN", "SB"])
def test_opening_range_each_position_matches_table_with_label(tools, position):
    rows = [r for r in csv_rows("opening_ranges") if r["position"] == position]
    env = tools.call("lookup_opening_range", {"position": position.lower()})
    assert env["ok"] and env["source"] == f"table:opening_ranges#{position}|*"
    open_hands = [r["hand"] for r in rows if r["action"] == "open"]
    assert set(env["result"]["hands"]) == set(open_hands) and env["result"]["n_hands"] == len(open_hands)
    assert env["result"]["n_combos"] == sum(int(r["combos"]) for r in rows if r["action"] == "open")
    assert env["result"]["label"] == "baseline (6-max, 100bb cash, expert-curated)"
    assert env["display"]["label"].startswith("baseline (6-max, 100bb cash,")


def test_opening_range_combo_totals_and_percent(tools):
    expected = {"UTG": (196, "14.8%"), "HJ": (256, "19.3%"), "CO": (378, "28.5%"), "BTN": (594, "44.8%"),
                "SB": (558, "42.1%")}
    for pos, (combos, pct) in expected.items():
        env = tools.call("lookup_opening_range", {"position": pos})
        assert env["result"]["n_combos"] == combos and env["display"]["percent_of_1326"] == pct


def test_opening_range_single_hand(tools):
    env = tools.call("lookup_opening_range", {"position": "UTG", "hand": "87s"})
    assert env["rows"][0]["action"] == "fold" and env["rows"][0]["entry_position"] == "HJ"
    assert env["source"] == "table:opening_ranges#UTG|87s"
    assert env["display"]["label"] == "baseline (6-max, 100bb cash, expert-curated)"
    hj = tools.call("lookup_opening_range", {"position": "HJ", "hand": "87s"})
    assert hj["rows"][0]["action"] == "open"
    assert tools.call("lookup_opening_range", {"position": "UTG", "hand": "55"})["rows"][0]["action"] == "open"
    assert tools.call("lookup_opening_range", {"position": "CO", "hand": "22"})["rows"][0]["entry_position"] == "CO"


def test_opening_range_invalid(tools):
    assert tools.call("lookup_opening_range", {"position": "BB"})["error"] == "invalid_input"
    assert tools.call("lookup_opening_range", {"position": "UTG", "hand": "A"})["error"] == "invalid_input"


def test_combos_every_row_matches_csv(tools):
    for r in csv_rows("combos"):
        env = tools.call("lookup_combos", {"hand": r["hand"], "dead_cards_case": r["dead_cards_case"]})
        row = env["rows"][0]
        assert row["combos"] == int(r["combos"]) and row["total_combos"] == int(r["total_combos"])
        assert row["probability"] == float(r["probability"])
        assert row["suited_combos"] == (int(r["suited_combos"]) if r["suited_combos"] else None)
        assert env["source"] == f"table:combos#{r['hand']}|{r['dead_cards_case']}"


def test_combos_hand_verified_displays(tools):
    aa = tools.call("lookup_combos", {"hand": "AA"})
    assert {k: v for k, v in aa["display"].items() if k not in ("deck_size", "blockers")} == {
        "hand": "AA", "dead_cards_case": "none", "combos": "6", "total_combos": "1,326", "probability": "0.45%"}
    assert aa["display"]["deck_size"] == "52" and "removes" in aa["display"]["blockers"]
    ak = tools.call("lookup_combos", {"hand": "ak"})
    assert (ak["display"]["combos"], ak["display"]["suited_combos"], ak["display"]["offsuit_combos"]) == ("16", "4", "12")
    held = tools.call("lookup_combos", {"hand": "AK", "dead_cards_case": "HELD_a"})
    assert (held["display"]["combos"], held["display"]["suited_combos"], held["display"]["offsuit_combos"],
            held["display"]["total_combos"]) == ("12", "3", "9", "1,275")
    assert held["source"] == "table:combos#AK|held_A"


def test_combos_invalid_case_and_hand(tools):
    assert tools.call("lookup_combos", {"hand": "AA", "dead_cards_case": "held_As"})["error"] == "invalid_input"
    assert tools.call("lookup_combos", {"hand": "AAo"})["error"] == "invalid_input"


def test_every_table_is_covered_by_a_lookup_tool(tools):
    assert set(KEY_COLUMNS) == set(HEADERS)
    assert len([n for n in tools.names() if n.startswith("lookup_")]) == 8
