"""Validation of the generated statistics tables (stats-table-spec checks, DESIGN section 5).

`validate_tables(tables_dir)` returns one `CheckResult` per check and never raises on bad data: a missing or
malformed table is a failed check. `run_validation` prints the check list and returns a process exit code.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Callable

from .table_spec import (
    DEFAULT_SOURCE_DIR, EXPECTED_ROWS, HEADERS, KEY_COLUMNS, NESTED_POSITIONS, POSITIONS, PROB_COLUMNS, RANKS,
    TABLE_ORDER, canonical_classes, class_combos, row_key,
)

Rows = list[dict[str, str]]
Tables = dict[str, Rows]

TOTAL_5CARD = math.comb(52, 5)
TOTAL_7CARD = math.comb(52, 7)
RANGE_COMBOS = {"UTG": 196, "HJ": 256, "CO": 378, "BTN": 594, "SB": 558}  # PRD 4.1.3
# Independent Monte Carlo values of the poker-domain-expert (scripts/verify_equity.c randclass, millions of
# trials, seed 7): AA 85.2%, 72o 34.6%, AKo 65.3%. Tolerance 0.5 pp.
EXPERT_MC = {"AA": 0.852173, "72o": 0.346062, "AKo": 0.653363}


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


def load_tables(tables_dir: Path) -> Tables:
    tables: Tables = {}
    for name in TABLE_ORDER:
        path = Path(tables_dir) / f"{name}.csv"
        if not path.exists():
            raise FileNotFoundError(f"missing table file {path}")
        with path.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames != HEADERS[name]:
                raise ValueError(f"{name}.csv header {reader.fieldnames} != {HEADERS[name]}")
            tables[name] = list(reader)
    return tables


def _by_key(tables: Tables, name: str) -> dict[str, dict[str, str]]:
    return {row_key(name, r): r for r in tables[name]}


# ---- individual checks: each returns (ok, detail) --------------------------------------------

def check_row_counts(t: Tables) -> tuple[bool, str]:
    problems = []
    for name in TABLE_ORDER:
        n = len(t[name])
        if n != EXPECTED_ROWS[name]:
            problems.append(f"{name} has {n} rows, expected {EXPECTED_ROWS[name]}")
        keys = [row_key(name, r) for r in t[name]]
        if len(set(keys)) != len(keys):
            problems.append(f"{name} has duplicate keys")
    return not problems, "; ".join(problems) or "row counts " + ", ".join(
        f"{n}={EXPECTED_ROWS[n]}" for n in TABLE_ORDER)


def check_sums(t: Tables) -> tuple[bool, str]:
    problems = []
    # combos of the 169 classes with nothing held
    classes = set(canonical_classes())
    total = sum(int(r["combos"]) for r in t["combos"] if r["dead_cards_case"] == "none" and r["hand"] in classes)
    if total != 1326:
        problems.append(f"combos(none) over 169 classes sums to {total}, expected 1326")
    preflop = sum(int(r["combos"]) for r in t["preflop_vs_random"])
    if preflop != 1326:
        problems.append(f"preflop_vs_random combos sum to {preflop}, expected 1326")
    for context, expect in (("5card", TOTAL_5CARD), ("7card", TOTAL_7CARD)):
        rows = [r for r in t["hand_category_probs"] if r["context"] == context]
        combos = sum(int(r["combos"]) for r in rows)
        if combos != expect:
            problems.append(f"{context} combos sum to {combos}, expected {expect}")
        derived = sum(Fraction(int(r["combos"]), expect) for r in rows)
        if abs(float(derived) - 1.0) > 1e-9:
            problems.append(f"{context} probabilities sum to {float(derived)}")
        for r in rows:  # stored 6-decimal value must agree with combos / total
            if abs(float(r["probability"]) - int(r["combos"]) / expect) > 5.1e-7:
                problems.append(f"{context}|{r['category']} probability disagrees with combos/total")
        stored = sum(float(r["probability"]) for r in rows)
        if abs(stored - 1.0) > 9 * 5.1e-7:
            problems.append(f"{context} stored probabilities sum to {stored}")
    return not problems, "; ".join(problems) or (
        "combos(none)=1326; 5-card total 2,598,960; 7-card total 133,784,560; probabilities sum to 1 (1e-9, from combos)")


def check_symmetry(t: Tables) -> tuple[bool, str]:
    problems = []
    for r in t["headsup_matchups"]:
        k = f"{r['hand_a']}|{r['hand_b']}"
        if abs(float(r["equity_a"]) + float(r["equity_b"]) - 1) > 1e-6:
            problems.append(f"{k} equity_a + equity_b != 1")
        if abs(float(r["win_a"]) + float(r["tie"]) + float(r["win_b"]) - 1) > 1e-6:
            problems.append(f"{k} win_a + tie + win_b != 1")
    return not problems, "; ".join(problems) or "equity_a + equity_b = 1 and win_a + tie + win_b = 1 for all 26 matchups"


def _strictly(values: list[float], increasing: bool) -> bool:
    return all((b > a) if increasing else (b < a) for a, b in zip(values, values[1:]))


def check_monotonicity(t: Tables) -> tuple[bool, str]:
    problems = []
    for street in ("flop->river", "turn->river"):
        rows = sorted((r for r in t["outs_to_equity"] if r["street"] == street), key=lambda r: int(r["outs"]))
        if [int(r["outs"]) for r in rows] != list(range(1, 21)):
            problems.append(f"outs_to_equity {street} lacks outs 1-20")
        if not _strictly([float(r["exact_probability"]) for r in rows], True):
            problems.append(f"outs_to_equity {street} not strictly increasing in outs")
    po = sorted(t["pot_odds"], key=lambda r: float(r["bet_fraction"]))
    for col, inc in (("required_equity", True), ("bluff_breakeven", True), ("mdf", False), ("pot_odds_ratio", False)):
        if not _strictly([float(r[col]) for r in po], inc):
            problems.append(f"pot_odds {col} not strictly {'increasing' if inc else 'decreasing'} with bet fraction")
    return not problems, "; ".join(problems) or "outs_to_equity strictly increasing; required_equity and bluff_breakeven rise, mdf and ratio fall with bet size"


def check_bounds(t: Tables) -> tuple[bool, str]:
    problems = []
    for name, cols in PROB_COLUMNS.items():
        for r in t[name]:
            for c in cols:
                v = float(r[c])
                if not (0.0 <= v <= 1.0) or math.isnan(v):
                    problems.append(f"{name}.{c} out of [0,1] at {row_key(name, r)}: {v}")
    return not problems, "; ".join(problems[:5]) or "all probability columns within [0, 1]"


def check_ranges(t: Tables) -> tuple[bool, str]:
    problems = []
    opens: dict[str, set[str]] = {p: set() for p in POSITIONS}
    combos = {p: 0 for p in POSITIONS}
    for r in t["opening_ranges"]:
        if r["action"] not in ("open", "fold"):
            problems.append(f"bad action {r['action']}")
        if r["position"] not in opens:
            problems.append(f"unknown position {r['position']}")
            continue
        if r["action"] == "open":
            opens[r["position"]].add(r["hand"])
            combos[r["position"]] += int(r["combos"])
    for p in POSITIONS:
        n_hands = sum(1 for r in t["opening_ranges"] if r["position"] == p)
        if n_hands != 169:
            problems.append(f"{p} has {n_hands} hands, expected 169")
    for a, b in zip(NESTED_POSITIONS, NESTED_POSITIONS[1:]):
        if not opens[a] <= opens[b]:
            problems.append(f"{a} range is not a subset of {b}: {sorted(opens[a] - opens[b])}")
    for p, expect in RANGE_COMBOS.items():
        if combos[p] != expect:
            problems.append(f"{p} has {combos[p]} open combos, expected {expect}")
    return not problems, "; ".join(problems) or "UTG<=HJ<=CO<=BTN nested (SB exempt); open combos " + ", ".join(
        f"{p} {combos[p]}" for p in POSITIONS)


def check_expert(t: Tables, source_dir: Path) -> tuple[bool, str]:
    problems = []
    path = Path(source_dir) / "matchups_expert_reference.csv"
    with path.open(newline="", encoding="utf-8") as fh:
        expert = {(r["hand_a"], r["hand_b"]): r for r in csv.DictReader(fh)}
    mine = {(r["hand_a"], r["hand_b"]): r for r in t["headsup_matchups"]}
    if set(expert) != set(mine):
        problems.append(f"matchup sets differ: only expert {sorted(set(expert) - set(mine))}, "
                        f"only table {sorted(set(mine) - set(expert))}")
    worst = 0.0
    for k in set(expert) & set(mine):
        for col in ("equity_a", "equity_b"):
            d = abs(float(expert[k][col]) - float(mine[k][col]))
            worst = max(worst, d)
            if d > 1e-4:
                problems.append(f"{k[0]}|{k[1]} {col} differs from expert by {d:.6f}")
    pre = _by_key(t, "preflop_vs_random")
    for hand, val in EXPERT_MC.items():
        d = abs(float(pre[hand]["equity"]) - val)
        if d > 0.005:
            problems.append(f"preflop {hand} equity differs from expert MC by {d:.4f}")
    return not problems, "; ".join(problems) or f"26 matchups within 1e-4 of expert (max diff {worst:.6f}); AA, 72o, AKo within 0.5 pp"


def check_combos(t: Tables) -> tuple[bool, str]:
    problems = []
    rows = _by_key(t, "combos")

    def val(h: str, case: str, col: str = "combos") -> int:
        return int(rows[f"{h}|{case}"][col])

    for h, case, expect in (("AA", "none", 6), ("AKs", "none", 4), ("AKo", "none", 12), ("AK", "none", 16),
                            ("AK", "held_A", 12), ("AA", "held_A", 3)):
        if val(h, case) != expect:
            problems.append(f"{h}|{case} = {val(h, case)}, expected {expect}")
    if val("AK", "held_A", "suited_combos") != 3 or val("AK", "held_A", "offsuit_combos") != 9:
        problems.append("AK|held_A split is not 3 suited + 9 offsuit")
    if float(rows["AA|none"]["probability"]) != 0.004525:
        problems.append(f"AA|none probability {rows['AA|none']['probability']} != 0.004525")
    cases = ["none"] + [f"held_{r}" for r in RANKS]
    for r in t["combos"]:
        total = int(r["total_combos"])
        if total != (1326 if r["dead_cards_case"] == "none" else 1275):
            problems.append(f"{row_key('combos', r)} total_combos {total}")
        if abs(float(r["probability"]) - int(r["combos"]) / total) > 1e-6:
            problems.append(f"{row_key('combos', r)} probability != combos/total")
        if r["suited_combos"] != "" and int(r["suited_combos"]) + int(r["offsuit_combos"]) != int(r["combos"]):
            problems.append(f"{row_key('combos', r)} suited + offsuit != combos")
    for hi, lo in ((RANKS[i], RANKS[j]) for i in range(13) for j in range(i + 1, 13)):
        for case in cases:
            if val(hi + lo + "s", case) + val(hi + lo + "o", case) != val(hi + lo, case):
                problems.append(f"{hi}{lo}s + {hi}{lo}o != {hi}{lo} for {case}")
    for h in canonical_classes():
        if val(h, "none") != class_combos(h):
            problems.append(f"{h}|none combos {val(h, 'none')} != {class_combos(h)}")
    return not problems, "; ".join(problems[:6]) or "AA=6, AK=16=4+12, AK held_A=12=3+9, probability=combos/total, suited+offsuit=combos for all rows"


def check_identities(t: Tables) -> tuple[bool, str]:
    problems = []
    fd = _by_key(t, "draw_probs")["flush_draw|flop->river"]
    if abs(float(fd["probability"]) - 378 / 1081) > 1e-6:
        problems.append(f"flush draw flop->river {fd['probability']} != 378/1081")
    flush7 = _by_key(t, "hand_category_probs")["7card|flush"]
    if int(flush7["combos"]) != 4_047_644:
        problems.append(f"7-card flush combos {flush7['combos']} != 4047644")
    for r in t["draw_probs"]:  # every draw row equals the exact hypergeometric (backdoor uses its own count)
        outs, unseen, k = int(r["outs"]), int(r["unseen"]), int(r["cards_to_come"])
        exact = (math.comb(outs, k) / math.comb(unseen, k) if r["draw"] == "backdoor_flush"
                 else 1 - math.comb(unseen - outs, k) / math.comb(unseen, k))
        if abs(exact - float(r["probability"])) > 5.1e-7:
            problems.append(f"{row_key('draw_probs', r)} probability {r['probability']} != exact {exact:.6f}")
    return not problems, "; ".join(problems[:5]) or "flush draw = 378/1081, 7-card flush = 4,047,644, every draw row equals its exact formula"


CHECKS: list[tuple[str, Callable[..., tuple[bool, str]]]] = [
    ("1 row counts and unique keys", check_row_counts),
    ("2 sums (combos, probabilities)", check_sums),
    ("3 symmetry", check_symmetry),
    ("4 monotonicity", check_monotonicity),
    ("5 bounds", check_bounds),
    ("6 range nesting and frequencies", check_ranges),
    ("7 expert cross-check", None),  # needs source_dir, handled below
    ("8a combos identities", check_combos),
    ("8 exactness identities", check_identities),
]


def validate_tables(tables_dir: Path, source_dir: Path = DEFAULT_SOURCE_DIR) -> list[CheckResult]:
    """Run every check; load failures and unexpected exceptions become failed checks."""
    try:
        tables = load_tables(Path(tables_dir))
    except Exception as exc:  # missing file, bad header, malformed csv
        return [CheckResult("0 load tables", False, f"{type(exc).__name__}: {exc}")]
    results = [CheckResult("0 load tables", True, f"{len(tables)} tables loaded from {tables_dir}")]
    for name, fn in CHECKS:
        try:
            ok, detail = check_expert(tables, source_dir) if fn is None else fn(tables)
        except Exception as exc:  # corrupted values must fail the check, never crash the run
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        results.append(CheckResult(name, ok, detail))
    return results


def run_validation(tables_dir: Path, source_dir: Path = DEFAULT_SOURCE_DIR, out=print) -> int:
    """Print the check list; return 0 if every check passed, 1 otherwise."""
    results = validate_tables(tables_dir, source_dir)
    for r in results:
        out(f"[{'PASS' if r.ok else 'FAIL'}] check {r.name}: {r.detail}")
    failed = [r for r in results if not r.ok]
    out(f"validation: {len(results) - len(failed)}/{len(results)} checks passed")
    return 0 if not failed else 1
