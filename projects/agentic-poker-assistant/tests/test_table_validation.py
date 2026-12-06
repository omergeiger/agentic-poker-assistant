"""Validation module: committed tables pass; every check has a negative test on a corrupted copy (AC-8)."""
import csv
import subprocess
import sys
from pathlib import Path

import pytest

from poker_assistant.table_spec import DEFAULT_SOURCE_DIR, HEADERS
from poker_assistant.table_validation import run_validation, validate_tables

ROOT = Path(__file__).resolve().parent.parent


def edit(tables: Path, name: str, fn):
    """Apply fn(rows) to table `name` (rows are dicts) and write it back."""
    path = tables / f"{name}.csv"
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    out = fn(rows)
    rows = rows if out is None else out
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=HEADERS[name], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def set_value(name, key_cols, key, col, value):
    def fn(rows):
        hit = [r for r in rows if tuple(r[c] for c in key_cols) == key]
        assert len(hit) == 1, (name, key)
        hit[0][col] = value
    return fn


def failed(tables: Path) -> list[str]:
    return [r.name for r in validate_tables(tables) if not r.ok]


def test_committed_tables_pass_all_checks():
    results = validate_tables(ROOT / "data" / "tables")
    assert len(results) == 10
    assert all(r.ok for r in results), [(r.name, r.detail) for r in results if not r.ok]


def test_run_validation_prints_list_and_returns_zero(tables_copy):
    lines = []
    assert run_validation(tables_copy, DEFAULT_SOURCE_DIR, out=lines.append) == 0
    assert sum(l.startswith("[PASS]") for l in lines) == 10 and lines[-1] == "validation: 10/10 checks passed"


def test_check1_dropped_row(tables_copy):
    edit(tables_copy, "pot_odds", lambda rows: rows[:-1])
    assert any(n.startswith("1 ") for n in failed(tables_copy))


def test_check1_duplicate_key(tables_copy):
    edit(tables_copy, "pot_odds", lambda rows: rows[:-1] + [dict(rows[0])])
    assert any(n.startswith("1 ") for n in failed(tables_copy))


def test_check2_category_combos_sum(tables_copy):
    edit(tables_copy, "hand_category_probs", set_value("hcp", ("context", "category"), ("5card", "flush"), "combos", "5109"))
    assert any(n.startswith("2 ") for n in failed(tables_copy))


def test_check2_class_combos_sum(tables_copy):
    edit(tables_copy, "combos", set_value("c", ("hand", "dead_cards_case"), ("AA", "none"), "combos", "7"))
    assert any(n.startswith("2 ") for n in failed(tables_copy))


def test_check3_symmetry(tables_copy):
    edit(tables_copy, "headsup_matchups", set_value("h", ("hand_a", "hand_b"), ("AA", "KK"), "equity_b", "0.2"))
    assert any(n.startswith("3 ") for n in failed(tables_copy))


def test_check3_win_tie_lose_sum(tables_copy):
    edit(tables_copy, "headsup_matchups", set_value("h", ("hand_a", "hand_b"), ("AA", "KK"), "tie", "0.5"))
    assert any(n.startswith("3 ") for n in failed(tables_copy))


def test_check4_outs_not_monotonic(tables_copy):
    edit(tables_copy, "outs_to_equity", set_value("o", ("outs", "street"), ("9", "flop->river"), "exact_probability", "0.1"))
    assert any(n.startswith("4 ") for n in failed(tables_copy))


def test_check4_required_equity_not_monotonic(tables_copy):
    edit(tables_copy, "pot_odds", set_value("p", ("bet_fraction",), ("1",), "required_equity", "0.1"))
    assert any(n.startswith("4 ") for n in failed(tables_copy))


def test_check5_probability_above_one(tables_copy):
    edit(tables_copy, "draw_probs", set_value("d", ("draw", "street"), ("gutshot", "flop->turn"), "probability", "1.2"))
    assert any(n.startswith("5 ") for n in failed(tables_copy))


def test_check5_negative_probability(tables_copy):
    edit(tables_copy, "preflop_vs_random", set_value("p", ("hand",), ("AA",), "tie", "-0.01"))
    assert any(n.startswith("5 ") for n in failed(tables_copy))


def test_check6_nesting_broken(tables_copy):
    # UTG opens AA but HJ folds it: UTG is no longer a subset of HJ
    edit(tables_copy, "opening_ranges", set_value("r", ("position", "hand"), ("HJ", "AA"), "action", "fold"))
    assert any(n.startswith("6 ") for n in failed(tables_copy))


def test_check6_frequency_changed(tables_copy):
    edit(tables_copy, "opening_ranges", set_value("r", ("position", "hand"), ("SB", "72o"), "action", "open"))
    assert any(n.startswith("6 ") for n in failed(tables_copy))


def test_check7_matchup_differs_from_expert(tables_copy):
    edit(tables_copy, "headsup_matchups", set_value("h", ("hand_a", "hand_b"), ("QQ", "AKo"), "equity_a", "0.568"))
    assert any(n.startswith("7 ") for n in failed(tables_copy))


def test_check7_preflop_off_expert(tables_copy):
    edit(tables_copy, "preflop_vs_random", set_value("p", ("hand",), ("72o",), "equity", "0.36"))
    assert any(n.startswith("7 ") for n in failed(tables_copy))


def test_check8a_combos_identity(tables_copy):
    edit(tables_copy, "combos", set_value("c", ("hand", "dead_cards_case"), ("AK", "held_A"), "combos", "13"))
    assert any(n.startswith("8a") for n in failed(tables_copy))


def test_check8a_probability_not_combos_over_total(tables_copy):
    edit(tables_copy, "combos", set_value("c", ("hand", "dead_cards_case"), ("KK", "none"), "probability", "0.01"))
    assert any(n.startswith("8a") for n in failed(tables_copy))


def test_check8_flush_draw_identity(tables_copy):
    edit(tables_copy, "draw_probs", set_value("d", ("draw", "street"), ("flush_draw", "flop->river"), "probability", "0.35"))
    assert any(n.startswith("8 ") for n in failed(tables_copy))


def test_check8_seven_card_flush_count(tables_copy):
    edit(tables_copy, "hand_category_probs", set_value("h", ("context", "category"), ("7card", "flush"), "combos", "4047645"))
    assert any(n.startswith("8 ") or n.startswith("2 ") for n in failed(tables_copy))


def test_missing_table_and_bad_header_fail_without_crashing(tables_copy):
    (tables_copy / "pot_odds.csv").unlink()
    res = validate_tables(tables_copy)
    assert len(res) == 1 and not res[0].ok and "pot_odds" in res[0].detail
    (tables_copy / "pot_odds.csv").write_text("a,b\n1,2\n")
    assert not validate_tables(tables_copy)[0].ok


def test_non_numeric_value_fails_cleanly(tables_copy):
    edit(tables_copy, "pot_odds", set_value("p", ("bet_fraction",), ("2",), "mdf", "abc"))
    assert not all(r.ok for r in validate_tables(tables_copy))


# ---- the generator entry point returns non-zero on a corrupted table (AC-8) ---------------------

def run_cli(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_tables.py"), *args],
                          capture_output=True, text=True, timeout=120)


def test_generator_validate_only_zero_on_committed_tables():
    r = run_cli("--validate-only")
    assert r.returncode == 0 and "10/10 checks passed" in r.stdout


def test_generator_validate_only_nonzero_on_corrupted_copy(tables_copy):
    edit(tables_copy, "draw_probs", set_value("d", ("draw", "street"), ("gutshot", "flop->turn"), "probability", "1.2"))
    r = run_cli("--validate-only", "--tables-dir", str(tables_copy))
    assert r.returncode != 0 and "[FAIL]" in r.stdout
