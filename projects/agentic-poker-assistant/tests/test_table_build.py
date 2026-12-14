"""Table generation: formulas against independent recomputation, determinism, manifest, committed tables."""
import csv
import hashlib
import json
import math
from fractions import Fraction

import pytest

from poker_assistant import table_build as tb
from poker_assistant.table_spec import (
    DEFAULT_SOURCE_DIR, DEFAULT_TABLES_DIR, EXPECTED_ROWS, HEADERS, TABLE_ORDER, canonical_classes, class_combos,
)


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ---- canonical hands ---------------------------------------------------------------------------

def test_169_canonical_classes_and_1326_combos():
    cls = canonical_classes()
    assert len(cls) == 169 and len(set(cls)) == 169
    assert sum(class_combos(h) for h in cls) == 1326
    assert sum(1 for h in cls if h[0] == h[1]) == 13
    assert sum(1 for h in cls if h.endswith("s")) == 78 and sum(1 for h in cls if h.endswith("o")) == 78


# ---- exact tables: independent recomputation in the test --------------------------------------

def test_five_card_counts_match_published_values():
    # Published 5-card counts (Wikipedia "Poker probability"); straight flush includes the 4 royals.
    assert tb.five_card_counts() == {
        "high_card": 1_302_540, "pair": 1_098_240, "two_pair": 123_552, "trips": 54_912, "straight": 10_200,
        "flush": 5_108, "full_house": 3_744, "quads": 624, "straight_flush": 40,
    }
    assert sum(tb.five_card_counts().values()) == math.comb(52, 5) == 2_598_960


def test_draw_probs_exact_values():
    rows, meta = tb.build_draw_probs()
    got = {(r[0], r[1]): r for r in rows}
    assert len(rows) == 25 and meta["method"] == "exact"
    # flop->river 9 outs: 1 - C(38,2)/C(47,2) = 378/1081
    assert got[("flush_draw", "flop->river")][5] == f"{378 / 1081:.6f}" == "0.349676"
    assert got[("flush_draw", "flop->turn")][5] == f"{9 / 47:.6f}"
    assert got[("flush_draw", "turn->river")][5] == f"{9 / 46:.6f}"
    assert got[("oesd", "flop->river")][5] == "0.314524"
    assert got[("set_from_pair", "flop->river")][5] == f"{1 - math.comb(45, 2) / math.comb(47, 2):.6f}"
    assert got[("backdoor_flush", "flop->river")][5] == "0.041628"      # 45/1081, about 4.2%
    assert got[("flush_draw_oesd", "turn->river")][5] == f"{15 / 46:.6f}"   # 32.6%, golden SIT-005


def test_outs_to_equity_values_and_rule_error():
    rows, _ = tb.build_outs_to_equity()
    got = {(r[0], r[1]): r for r in rows}
    assert len(rows) == 40
    assert float(got[("9", "flop->river")][2]) == pytest.approx(0.349676, abs=1e-6)
    assert float(got[("9", "flop->river")][3]) == 0.36
    assert float(got[("9", "flop->river")][4]) == pytest.approx(1.032377, abs=1e-6)   # +1.03 pp
    assert float(got[("9", "turn->river")][2]) == pytest.approx(9 / 46, abs=1e-6)       # 19.57%
    assert float(got[("9", "turn->river")][3]) == 0.18


def test_pot_odds_formulas():
    rows, _ = tb.build_pot_odds()
    got = {r[0]: [float(x) for x in r[1:]] for r in rows}
    assert list(got) == ["0.25", "0.33", "0.5", "0.66", "0.75", "1", "1.5", "2"]
    assert got["0.5"] == pytest.approx([3.0, 0.25, 2 / 3, 1 / 3], abs=1e-6)
    assert got["1"] == pytest.approx([2.0, 1 / 3, 0.5, 0.5], abs=1e-6)
    for s, (ratio, req, mdf, bluff) in got.items():
        f = float(s)
        assert ratio == pytest.approx((1 + f) / f, abs=1e-6)
        assert req == pytest.approx(f / (1 + 2 * f), abs=1e-6)
        assert mdf + bluff == pytest.approx(1.0, abs=2e-6)


def test_combos_table_values():
    rows, _ = tb.build_combos()
    assert len(rows) == EXPECTED_ROWS["combos"] == 247 * 14
    got = {(r[0], r[1]): r for r in rows}
    assert got[("AA", "none")][2:] == ["6", "", "", "1326", "0.004525"]
    assert got[("AK", "none")][2:5] == ["16", "4", "12"]
    assert got[("AK", "held_A")][2:6] == ["12", "3", "9", "1275"]
    assert got[("AA", "held_A")][2] == "3"
    assert got[("AKs", "held_A")][2:5] == ["3", "3", "0"]
    assert got[("AKo", "held_Q")][2] == "12"
    assert got[("72o", "held_7")][2] == "9"
    assert got[("JTs", "held_J")][2] == "3"
    assert sum(int(got[(h, "none")][2]) for h in canonical_classes()) == 1326


# ---- opening ranges ---------------------------------------------------------------------------

@pytest.mark.parametrize("tok,expected", [
    ("77+", ["AA", "KK", "QQ", "JJ", "TT", "99", "88", "77"]),
    ("ATs+", ["AKs", "AQs", "AJs", "ATs"]),
    ("A5s-A3s", ["A5s", "A4s", "A3s"]),
    ("55-33", ["55", "44", "33"]),
    ("T9o", ["T9o"]),
    ("KJo+", ["KQo", "KJo"]),
])
def test_expand_token(tok, expected):
    assert sorted(tb.expand_token(tok)) == sorted(expected)


def test_parse_baseline_matches_expert_frequencies():
    ranges = tb.parse_baseline(DEFAULT_SOURCE_DIR / "opening_ranges_baseline.txt")
    combos = {p: sum(class_combos(h) for h in hs) for p, hs in ranges.items()}
    assert combos == {"UTG": 196, "HJ": 256, "CO": 378, "BTN": 594, "SB": 558}
    assert ranges["UTG"] <= ranges["HJ"] <= ranges["CO"] <= ranges["BTN"]
    assert not ranges["SB"] >= ranges["BTN"]            # documented exception


def test_parse_baseline_rejects_bad_input(tmp_path):
    f = tmp_path / "b.txt"
    f.write_text("UTG: 77+ Z9s\nHJ: 22+\nCO: 22+\nBTN: 22+\nSB: 22+\n")
    with pytest.raises((ValueError, KeyError, IndexError)):
        tb.parse_baseline(f)
    g = tmp_path / "c.txt"
    g.write_text("UTG: 77+\n")
    with pytest.raises(ValueError):
        tb.parse_baseline(g)


def test_opening_ranges_rows_and_entry_position():
    rows, _ = tb.build_opening_ranges(DEFAULT_SOURCE_DIR)
    assert len(rows) == 845
    got = {(r[0], r[1]): r for r in rows}
    assert got[("UTG", "55")][2] == "open" and got[("UTG", "44")][2] == "fold"
    # golden-set lookups (PRD 4.1.3): 87s first opens from HJ, A9o from CO, 22 from CO, 55 smallest UTG pair
    assert got[("BTN", "87s")][4] == "HJ" and got[("BTN", "A9o")][4] == "CO" and got[("UTG", "22")][4] == "CO"
    assert got[("SB", "43s")][2] == "open"
    assert got[("UTG", "72o")][4] == "none"


# ---- Monte Carlo determinism ------------------------------------------------------------------

def test_preflop_vs_random_deterministic_regardless_of_worker_count(native_bin):
    a, ma = tb.build_preflop_vs_random(native_bin, 3000, 1)
    b, mb = tb.build_preflop_vs_random(native_bin, 3000, 8)
    assert a == b and ma == mb
    assert len(a) == 169 and ma["method"] == "monte_carlo" and ma["seed"] == 20260101 and ma["samples"] == 3000
    assert sorted(int(r[5]) for r in a) == list(range(1, 170))
    assert min(a, key=lambda r: int(r[5]))[0] == "AA"


# ---- full generation: reproducibility, manifest, committed files ------------------------------

def test_generated_csvs_are_byte_identical_to_committed(generated_dir):
    for name in TABLE_ORDER:
        assert (generated_dir / f"{name}.csv").read_bytes() == (DEFAULT_TABLES_DIR / f"{name}.csv").read_bytes(), name


def test_manifest_matches_files_and_spec_fields(generated_dir):
    for d in (generated_dir, DEFAULT_TABLES_DIR):
        m = json.loads((d / "MANIFEST.json").read_text())
        assert set(m["tables"]) == set(TABLE_ORDER)
        for name, t in m["tables"].items():
            assert t["sha256"] == hashlib.sha256((d / f"{name}.csv").read_bytes()).hexdigest()
            assert t["rows"] == EXPECTED_ROWS[name]
            for field in ("method", "seed", "samples", "max_std_error", "generator_version"):
                assert field in t
        assert "generated_at" in m
    g = json.loads((generated_dir / "MANIFEST.json").read_text())
    c = json.loads((DEFAULT_TABLES_DIR / "MANIFEST.json").read_text())
    g.pop("generated_at"), c.pop("generated_at")
    assert g == c                                           # only generated_at may differ
    pre = c["tables"]["preflop_vs_random"]
    assert pre["method"] == "monte_carlo" and pre["samples"] == 2_000_000 and pre["max_std_error"] <= 0.0004
    assert c["tables"]["headsup_matchups"]["method"] == "exact"


def test_committed_csv_format():
    for name in TABLE_ORDER:
        raw = (DEFAULT_TABLES_DIR / f"{name}.csv").read_bytes()
        assert b"\r" not in raw and raw.endswith(b"\n")
        assert list(read(DEFAULT_TABLES_DIR / f"{name}.csv")[0].keys()) == HEADERS[name]
    for r in read(DEFAULT_TABLES_DIR / "preflop_vs_random.csv"):
        for col in ("equity", "win", "tie", "std_error"):
            assert len(r[col].split(".")[1]) == 6               # 6 decimals


def test_committed_tables_match_independent_known_values():
    pre = {r["hand"]: r for r in read(DEFAULT_TABLES_DIR / "preflop_vs_random.csv")}
    assert float(pre["AA"]["equity"]) == pytest.approx(0.852, abs=0.005)
    assert float(pre["72o"]["equity"]) == pytest.approx(0.346, abs=0.005)
    assert pre["AA"]["rank"] == "1" and int(pre["72o"]["rank"]) >= 160
    assert max(float(r["std_error"]) for r in pre.values()) <= 0.0004
    hu = {(r["hand_a"], r["hand_b"]): r for r in read(DEFAULT_TABLES_DIR / "headsup_matchups.csv")}
    assert float(hu[("QQ", "AKo")]["equity_b"]) == pytest.approx(0.4324, abs=0.0001)
    assert float(hu[("AA", "KK")]["equity_a"]) == pytest.approx(0.8195, abs=0.0001)
    assert hu[("AA", "KK")]["n_suit_pairs"] == "36"
    assert float(hu[("AKs", "AQs")]["equity_a"]) == pytest.approx(0.7128, abs=0.0001)
    cat = {(r["context"], r["category"]): int(r["combos"]) for r in read(DEFAULT_TABLES_DIR / "hand_category_probs.csv")}
    assert cat[("7card", "high_card")] == 23_294_460 and cat[("7card", "pair")] == 58_627_800
    assert cat[("7card", "two_pair")] == 31_433_400 and cat[("7card", "trips")] == 6_461_620
    assert cat[("5card", "pair")] == 1_098_240
    assert Fraction(cat[("7card", "flush")], math.comb(52, 7)) == Fraction(4_047_644, 133_784_560)


def test_rebuild_with_unchanged_tables_keeps_the_manifest_timestamp(tmp_path):
    from poker_assistant.table_build import keep_unchanged_timestamp
    old = {"generator": "g", "generated_at": "2026-01-01T00:00:00Z", "tables": {"a": {"sha256": "x"}}}
    path = tmp_path / "MANIFEST.json"
    path.write_text(json.dumps(old))
    same = {"generator": "g", "generated_at": "2026-12-14T00:00:00Z", "tables": {"a": {"sha256": "x"}}}
    keep_unchanged_timestamp(same, path)
    assert same["generated_at"] == "2026-01-01T00:00:00Z"
    changed = {"generator": "g", "generated_at": "2026-12-14T00:00:00Z", "tables": {"a": {"sha256": "y"}}}
    keep_unchanged_timestamp(changed, path)
    assert changed["generated_at"] == "2026-12-14T00:00:00Z"
    fresh = {"generator": "g", "generated_at": "2026-12-14T00:00:00Z", "tables": {}}
    keep_unchanged_timestamp(fresh, tmp_path / "missing.json")
    assert fresh["generated_at"] == "2026-12-14T00:00:00Z"
