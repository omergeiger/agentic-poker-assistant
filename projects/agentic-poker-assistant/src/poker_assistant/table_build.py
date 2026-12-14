"""Deterministic construction of the eight statistics tables (DESIGN section 5, stats-table-spec).

Everything is exact (fractions, combinatorics, enumeration by equity_core) except `preflop_vs_random`,
a fixed-seed Monte Carlo run. Same inputs give byte-identical CSVs.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from typing import Callable

from .native_build import run_native
from .table_spec import (
    BET_FRACTIONS, DEFAULT_SOURCE_DIR, HAND_CATEGORIES, HEADERS, POSITIONS, RANKS, STREETS, TABLE_ORDER,
    canonical_classes, class_combos,
)

GENERATOR_VERSION = "1.0.0"
SEED = 20260101
TRIALS_PER_HAND = 2_000_000
PARTS = 12  # work split for exact enumeration; sums are integers so the split never changes results

# The 26 matchups of PRD 4.1.2, in the order of data/source/matchups_expert_reference.csv.
MATCHUPS = [
    ("AA", "KK"), ("AA", "AKs"), ("AA", "AKo"), ("KK", "AKo"), ("QQ", "AKo"), ("QQ", "AKs"), ("JJ", "AKo"),
    ("TT", "AQo"), ("22", "AKo"), ("22", "AKs"), ("77", "AQo"), ("AKo", "AQo"), ("AKs", "AQs"), ("AQo", "AJo"),
    ("AKo", "KQo"), ("ATs", "AJo"), ("JTs", "22"), ("87s", "QQ"), ("76s", "AKo"), ("JTs", "AA"), ("T9s", "55"),
    ("65s", "JJ"), ("AKo", "72o"), ("QQ", "JTs"), ("AKo", "87s"), ("99", "AJs"),
]

OPEN_SOURCE = "expert-curated baseline (6-max, 100bb cash)"
OPEN_ASSUMPTIONS = (
    "100bb effective; no ante; rake ignored; open-raise to 2.5bb (SB raises to 3bb); raise-or-fold, no limping; "
    "all earlier players folded; standard opponents; pure strategy; not solver output"
)


def fmt6(x: float | Fraction) -> str:
    return f"{float(x):.6f}"


def micro(x: Fraction) -> int:
    """Round a fraction to integer millionths (half up)."""
    return int((x * 1_000_000 + Fraction(1, 2)).__floor__())


def micro_str(u: int) -> str:
    return f"{u // 1_000_000}.{u % 1_000_000:06d}"


def hypergeom_hit(unseen: int, outs: int, k: int) -> Fraction:
    """Exact 1 - C(unseen-outs, k) / C(unseen, k)."""
    return 1 - Fraction(math.comb(unseen - outs, k), math.comb(unseen, k))


# ----------------------------------------------------------------------------------------------
# Table builders. Each returns (rows, meta) where rows is a list of lists of strings in HEADERS order.
# ----------------------------------------------------------------------------------------------

def build_preflop_vs_random(binary: Path, trials: int, workers: int) -> tuple[list[list[str]], dict]:
    hands = canonical_classes()

    def one(item: tuple[int, str]) -> dict:
        idx, hand = item
        return run_native(binary, "rand_class", hand, trials, SEED * 1000 + idx)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, list(enumerate(hands))))
    stats = []
    for hand, res in zip(hands, results):
        n, win, tie = res["trials"], res["win"], res["tie"]
        eq = Fraction(2 * win + tie, 2 * n)
        ex2 = Fraction(4 * win + tie, 4 * n)  # E[x^2] with x in {1, 0.5, 0}
        var = ex2 - eq * eq
        se = math.sqrt(float(var) / n)
        stats.append((hand, eq, Fraction(win, n), Fraction(tie, n), n, se))
    order = sorted(range(len(hands)), key=lambda i: (-stats[i][1], stats[i][0]))
    rank = {order[pos]: pos + 1 for pos in range(len(order))}
    rows = []
    for i, (hand, eq, w, t, n, se) in enumerate(stats):
        rows.append([hand, fmt6(eq), fmt6(w), fmt6(t), str(class_combos(hand)), str(rank[i]), str(n), fmt6(se)])
    meta = {
        "method": "monte_carlo", "seed": SEED, "samples": trials,
        "max_std_error": round(max(s[5] for s in stats), 6),
        "seed_rule": "per-hand seed = seed * 1000 + index of the hand in canonical order",
    }
    return rows, meta


def build_headsup_matchups(binary: Path, workers: int) -> tuple[list[list[str]], dict]:
    jobs = [(a, b, part) for a, b in MATCHUPS for part in range(PARTS)]

    def one(job: tuple[str, str, int]) -> dict:
        a, b, part = job
        return run_native(binary, "class_hh", a, b, part, PARTS)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, jobs))
    rows = []
    for m, (a, b) in enumerate(MATCHUPS):
        parts = results[m * PARTS:(m + 1) * PARTS]
        pairs = sum(p["pairs"] for p in parts)
        w, t, l = (sum(p[k] for p in parts) for k in ("win", "tie", "lose"))
        total = w + t + l
        win_a = micro(Fraction(w, total))
        tie = micro(Fraction(t, total))
        eq_a = micro(Fraction(2 * w + t, 2 * total))
        # stored so that win_a + tie + win_b = 1 and equity_a + equity_b = 1 exactly in millionths
        rows.append([a, b, micro_str(eq_a), micro_str(win_a), micro_str(tie), micro_str(1_000_000 - win_a - tie),
                     micro_str(1_000_000 - eq_a), str(pairs)])
    meta = {"method": "exact", "seed": None, "samples": 1712304, "max_std_error": 0.0,
            "note": "samples = boards per suit pair (C(48,5)); every non-conflicting suit pair enumerated"}
    return rows, meta


def five_card_counts() -> dict[str, int]:
    c = math.comb
    high_straight_free = c(13, 5) - 10
    counts = {
        "high_card": high_straight_free * (4 ** 5 - 4),
        "pair": 13 * c(4, 2) * c(12, 3) * 4 ** 3,
        "two_pair": c(13, 2) * c(4, 2) ** 2 * 44,
        "trips": 13 * c(4, 3) * c(12, 2) * 16,
        "straight": 10 * (4 ** 5 - 4),
        "flush": 4 * high_straight_free,
        "full_house": 13 * c(4, 3) * 12 * c(4, 2),
        "quads": 13 * 48,
        "straight_flush": 40,
    }
    return counts


def build_hand_category_probs(binary: Path, workers: int) -> tuple[list[list[str]], dict]:
    five = five_card_counts()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        parts = list(pool.map(lambda p: run_native(binary, "cats7", p, PARTS), range(PARTS)))
    seven = {cat: sum(p[cat] for p in parts) for cat in HAND_CATEGORIES}
    rows = []
    for context, counts in (("5card", five), ("7card", seven)):
        total = sum(counts.values())
        for cat in HAND_CATEGORIES:
            rows.append([context, cat, str(counts[cat]), fmt6(Fraction(counts[cat], total))])
    meta = {"method": "exact", "seed": None, "samples": None, "max_std_error": 0.0}
    return rows, meta


DRAWS = [
    ("flush_draw", 9), ("oesd", 8), ("gutshot", 4), ("double_gutshot", 8), ("flush_draw_oesd", 15),
    ("flush_draw_gutshot", 12), ("two_overcards", 6), ("set_from_pair", 2),
]
STREET_PARAMS = {"flop->turn": (47, 1), "turn->river": (46, 1), "flop->river": (47, 2)}


def build_draw_probs() -> tuple[list[list[str]], dict]:
    rows = []
    for draw, outs in DRAWS:
        for street in STREETS:
            unseen, k = STREET_PARAMS[street]
            rows.append([draw, street, str(outs), str(unseen), str(k), fmt6(hypergeom_hit(unseen, outs, k))])
    # backdoor flush: three to a suit on the flop, 10 suited cards unseen, both turn and river must be of the suit
    rows.append(["backdoor_flush", "flop->river", "10", "47", "2", fmt6(Fraction(math.comb(10, 2), math.comb(47, 2)))])
    return rows, {"method": "exact", "seed": None, "samples": None, "max_std_error": 0.0}


def build_outs_to_equity() -> tuple[list[list[str]], dict]:
    rows = []
    for street, mult in (("flop->river", 4), ("turn->river", 2)):
        unseen, k = STREET_PARAMS[street]
        for outs in range(1, 21):
            exact = hypergeom_hit(unseen, outs, k)
            rule = Fraction(mult * outs, 100)
            rows.append([str(outs), street, fmt6(exact), fmt6(rule), fmt6((rule - exact) * 100)])
    return rows, {"method": "exact", "seed": None, "samples": None, "max_std_error": 0.0}


def build_pot_odds() -> tuple[list[list[str]], dict]:
    rows = []
    for s in BET_FRACTIONS:
        f = Fraction(s)
        rows.append([s, fmt6((1 + f) / f), fmt6(f / (1 + 2 * f)), fmt6(1 / (1 + f)), fmt6(f / (1 + f))])
    return rows, {"method": "exact", "seed": None, "samples": None, "max_std_error": 0.0}


def expand_token(tok: str) -> list[str]:
    """Expand one token of the baseline range grammar (77+, ATs+, A5s-A3s, T9o, ...) into hand classes."""
    if "-" in tok:
        lo, hi = tok.split("-")
        if lo[0] == lo[1]:
            i, j = sorted((RANKS.index(lo[0]), RANKS.index(hi[0])))
            return [RANKS[k] * 2 for k in range(i, j + 1)]
        i, j = sorted((RANKS.index(lo[1]), RANKS.index(hi[1])))
        return [lo[0] + RANKS[k] + lo[2] for k in range(i, j + 1)]
    if tok.endswith("+"):
        t = tok[:-1]
        if t[0] == t[1]:
            return [RANKS[k] * 2 for k in range(RANKS.index(t[0]) + 1)]
        return [t[0] + RANKS[k] + t[2] for k in range(RANKS.index(t[0]) + 1, RANKS.index(t[1]) + 1)]
    return [tok]


def parse_baseline(path: Path) -> dict[str, set[str]]:
    valid = set(canonical_classes())
    ranges: dict[str, set[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or ":" not in line:
            continue
        pos, toks = line.split(":", 1)
        hands: set[str] = set()
        for tok in toks.split():
            for h in expand_token(tok):
                if h not in valid:
                    raise ValueError(f"baseline token {tok!r} expands to invalid hand {h!r} in {pos}")
                hands.add(h)
        ranges[pos.strip()] = hands
    missing = [p for p in POSITIONS if p not in ranges]
    if missing:
        raise ValueError(f"baseline file lacks positions {missing}")
    return ranges


def build_opening_ranges(source_dir: Path) -> tuple[list[list[str]], dict]:
    ranges = parse_baseline(source_dir / "opening_ranges_baseline.txt")
    nested = ["UTG", "HJ", "CO", "BTN"]

    def entry(hand: str) -> str:
        for p in nested:
            if hand in ranges[p]:
                return p
        return "SB_only" if hand in ranges["SB"] else "none"

    rows = []
    for pos in POSITIONS:
        for hand in canonical_classes():
            rows.append([pos, hand, "open" if hand in ranges[pos] else "fold", str(class_combos(hand)),
                         entry(hand), OPEN_SOURCE, OPEN_ASSUMPTIONS])
    return rows, {"method": "sourced", "seed": None, "samples": None, "max_std_error": 0.0,
                  "source_file": "data/source/opening_ranges_baseline.txt"}


def _hand_class_of(c1: tuple[int, int], c2: tuple[int, int]) -> tuple[str, str]:
    """Return (class, rank-pair aggregate) of two cards given as (rank_index_in_RANKS, suit)."""
    (r1, s1), (r2, s2) = sorted((c1, c2))
    hi, lo = RANKS[r1], RANKS[r2]
    if r1 == r2:
        return hi + lo, hi + lo
    return hi + lo + ("s" if s1 == s2 else "o"), hi + lo


def build_combos() -> tuple[list[list[str]], dict]:
    classes = canonical_classes()
    aggregates = [RANKS[i] + RANKS[j] for i in range(13) for j in range(i + 1, 13)]
    cases = ["none"] + [f"held_{r}" for r in RANKS]
    rows = []
    cache: dict[str, tuple[dict[str, int], int]] = {}
    for case in cases:
        deck = [(r, s) for r in range(13) for s in range(4)]
        if case != "none":
            deck.remove((RANKS.index(case[-1]), 3))  # one specific card of that rank (symmetric in suit)
        counts: dict[str, int] = {}
        for c1, c2 in combinations(deck, 2):
            cls, agg = _hand_class_of(c1, c2)
            counts[cls] = counts.get(cls, 0) + 1
            if cls[0] != cls[1]:
                counts[agg] = counts.get(agg, 0) + 1
        cache[case] = (counts, len(deck) * (len(deck) - 1) // 2)
    for hand in classes + aggregates:
        for case in cases:
            counts, total = cache[case]
            n = counts.get(hand, 0)
            if len(hand) == 2 and hand[0] == hand[1]:
                s_c = o_c = ""  # pairs have no suited/offsuit split
            elif len(hand) == 3:
                s_c, o_c = (str(n), "0") if hand[2] == "s" else ("0", str(n))
            else:  # rank-pair aggregate: suited + offsuit
                s_c, o_c = str(counts.get(hand + "s", 0)), str(counts.get(hand + "o", 0))
            rows.append([hand, case, str(n), s_c, o_c, str(total), fmt6(Fraction(n, total))])
    return rows, {"method": "exact", "seed": None, "samples": None, "max_std_error": 0.0}


# ----------------------------------------------------------------------------------------------
# Writing, hashing, manifest
# ----------------------------------------------------------------------------------------------

def csv_bytes(table: str, rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADERS[table])
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def keep_unchanged_timestamp(manifest: dict, old_path: Path) -> None:
    """If the manifest at old_path matches `manifest` apart from `generated_at`, reuse its timestamp, so a rebuild with
    unchanged tables (e.g. scripts/setup.sh on a fresh clone) leaves the tracked MANIFEST.json as it was."""
    try:
        old = json.loads(old_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(old, dict) and "generated_at" in old and \
            {k: v for k, v in old.items() if k != "generated_at"} == \
            {k: v for k, v in manifest.items() if k != "generated_at"}:
        manifest["generated_at"] = old["generated_at"]


def generate_all(out_dir: Path, binary: Path, source_dir: Path = DEFAULT_SOURCE_DIR,
                 trials: int = TRIALS_PER_HAND, workers: int | None = None,
                 log: Callable[[str], None] = lambda s: None) -> dict:
    """Build all tables into out_dir and write MANIFEST.json. Returns the manifest dict."""
    workers = workers or os.cpu_count() or 4
    out_dir.mkdir(parents=True, exist_ok=True)
    builders: dict[str, Callable[[], tuple[list[list[str]], dict]]] = {
        "preflop_vs_random": lambda: build_preflop_vs_random(binary, trials, workers),
        "headsup_matchups": lambda: build_headsup_matchups(binary, workers),
        "hand_category_probs": lambda: build_hand_category_probs(binary, workers),
        "draw_probs": build_draw_probs,
        "outs_to_equity": build_outs_to_equity,
        "pot_odds": build_pot_odds,
        "opening_ranges": lambda: build_opening_ranges(source_dir),
        "combos": build_combos,
    }
    tables: dict[str, dict] = {}
    for name in TABLE_ORDER:
        log(f"building {name} ...")
        rows, meta = builders[name]()
        data = csv_bytes(name, rows)
        (out_dir / f"{name}.csv").write_bytes(data)
        tables[name] = {"rows": len(rows), "sha256": hashlib.sha256(data).hexdigest(),
                        "generator_version": GENERATOR_VERSION, **meta}
        log(f"  {name}: {len(rows)} rows")
    manifest = {
        "generator": "scripts/generate_tables.py",
        "generator_version": GENERATOR_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tables": tables,
    }
    keep_unchanged_timestamp(manifest, out_dir / "MANIFEST.json")
    (out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest
