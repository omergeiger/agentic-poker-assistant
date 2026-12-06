"""Reference spot-checks: pass on the committed tables, fail on corrupted ones, script exit codes."""
import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from poker_assistant import reference_checks as rc
from poker_assistant.table_spec import DEFAULT_TABLES_DIR, HEADERS

ROOT = Path(__file__).resolve().parent.parent


def corrupt(tables: Path, name: str, key_cols, key, col, value):
    path = tables / f"{name}.csv"
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    hit = [r for r in rows if tuple(r[c] for c in key_cols) == key]
    assert len(hit) == 1
    hit[0][col] = value
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=HEADERS[name], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def test_references_file_has_ten_references_with_sources():
    refs = rc.load_references(DEFAULT_TABLES_DIR / "REFERENCES.md")
    assert {r["id"] for r in refs} == {str(i) for i in range(1, 11)}
    assert all(r["source"] and "expected" in r and r["mode"] for r in refs)


def test_all_ten_references_pass_on_committed_tables():
    results = rc.check_references(DEFAULT_TABLES_DIR)
    assert all(r.ok for r in results), [(r.ref_id, r.name, r.detail) for r in results if not r.ok]
    assert len({r.ref_id for r in results}) == 10 and len(results) >= 20


def test_reference_values_independent_of_table_code():
    """Recompute the exact references here from first principles (math.comb / fractions), not from the generator."""
    from fractions import Fraction
    from math import comb
    tables = {r.ref_id + "|" + r.name: r for r in rc.check_references(DEFAULT_TABLES_DIR)}
    assert tables
    assert 4 * (comb(13, 5) - 10) == 5108
    assert round(1 - comb(38, 2) / comb(47, 2), 4) == 0.3497
    assert round(1 - comb(39, 2) / comb(47, 2), 4) == 0.3145
    assert Fraction(comb(4, 2), comb(52, 2)) == Fraction(6, 1326) == Fraction(1, 221)
    assert (Fraction(150, 50), Fraction(50, 200), round(100 / 150, 4)) == (3, Fraction(1, 4), 0.6667)


@pytest.mark.parametrize("table,key_cols,key,col,bad", [
    ("preflop_vs_random", ("hand",), ("AA",), "equity", "0.9"),
    ("preflop_vs_random", ("hand",), ("72o",), "equity", "0.30"),
    ("headsup_matchups", ("hand_a", "hand_b"), ("QQ", "AKo"), "equity_b", "0.5"),
    ("headsup_matchups", ("hand_a", "hand_b"), ("AA", "KK"), "equity_a", "0.83"),
    ("hand_category_probs", ("context", "category"), ("7card", "flush"), "combos", "4047645"),
    ("hand_category_probs", ("context", "category"), ("5card", "flush"), "combos", "5109"),
    ("draw_probs", ("draw", "street"), ("flush_draw", "flop->river"), "probability", "0.35"),
    ("draw_probs", ("draw", "street"), ("oesd", "flop->river"), "probability", "0.3150"),
    ("combos", ("hand", "dead_cards_case"), ("AA", "none"), "combos", "7"),
    ("pot_odds", ("bet_fraction",), ("0.5",), "mdf", "0.6"),
])
def test_corrupted_value_fails_reference_check(tables_copy, table, key_cols, key, col, bad):
    corrupt(tables_copy, table, key_cols, key, col, bad)
    refs = DEFAULT_TABLES_DIR / "REFERENCES.md"
    results = rc.check_references(tables_copy, refs)
    assert any(not r.ok for r in results)
    assert rc.run_reference_check(tables_copy, refs, out=lambda s: None) == 1


def test_script_exit_codes(tables_copy):
    ok = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_references.py")], capture_output=True, text=True, timeout=60)
    assert ok.returncode == 0 and ok.stdout.count("[PASS]") >= 10 and "10 distinct references pass" in ok.stdout
    corrupt(tables_copy, "preflop_vs_random", ("hand",), ("AA",), "equity", "0.9")
    bad = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_references.py"), "--tables-dir", str(tables_copy),
                          "--references", str(DEFAULT_TABLES_DIR / "REFERENCES.md")], capture_output=True, text=True, timeout=60)
    assert bad.returncode != 0 and "[FAIL]" in bad.stdout


def test_missing_references_file_fails(tmp_path):
    res = rc.check_references(DEFAULT_TABLES_DIR, tmp_path / "nope.md")
    assert len(res) == 1 and not res[0].ok


def test_fewer_than_eight_references_fails(tmp_path):
    refs = rc.load_references(DEFAULT_TABLES_DIR / "REFERENCES.md")
    few = [r for r in refs if r["id"] in ("1", "2", "7")]
    f = tmp_path / "REFERENCES.md"
    f.write_text("```json\n" + json.dumps(few) + "\n```\n")
    assert rc.run_reference_check(DEFAULT_TABLES_DIR, f, out=lambda s: None) == 1


def test_match_modes():
    assert rc._matches("round4", 0.349676, 0.3497, 0)
    assert not rc._matches("round4", 0.35, 0.3497, 0)
    assert rc._matches("abs", 0.853, 0.852, 0.005) and not rc._matches("abs", 0.86, 0.852, 0.005)
    assert rc._matches("int", 6.0, 6, 0) and not rc._matches("int", 7.0, 6, 0)
    with pytest.raises(ValueError):
        rc._matches("bogus", 1, 1, 0)
