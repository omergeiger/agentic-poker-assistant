"""The eight table lookup tools (FR-4). Each reads its generated CSV once (cached) and returns the envelope
of DESIGN 4.2 with `rows` (typed values), `source` = `table:<name>#<row key>` and ready-to-copy `display` strings.
"""
from __future__ import annotations

import csv
import re
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from ..cards import CardError, normalize_hand
from ..render import fmt_int, fmt_num, fmt_pct, fmt_pp, fmt_ratio
from ..table_spec import BET_FRACTIONS, HAND_CATEGORIES, POSITIONS, RANKS, STREETS, canonical_classes, row_key
from .envelope import ToolInvalidInput, ToolNotFound, ok, to_fraction, to_int

OPENING_LABEL = "baseline (6-max, 100bb cash, expert-curated)"
DRAWS = ["flush_draw", "oesd", "gutshot", "double_gutshot", "flush_draw_oesd", "flush_draw_gutshot",
         "two_overcards", "set_from_pair", "backdoor_flush"]
CONTEXTS = ["5card", "7card"]
OUTS_STREETS = ["flop->river", "turn->river"]
DECK_SIZE = "52"                 # definitional constants shown in displays so the number is a tool result (D2)
TOTAL_HANDS = "169"              # starting-hand classes
TOTAL_COMBOS = "1,326"           # hole-card combinations
BLOCKERS_NOTE = ("each card you hold removes one card of its rank from the deck, so it removes combos from "
                 "the opponent's range")
_INT_COLUMNS = {"combos", "rank", "trials", "n_suit_pairs", "outs", "unseen", "cards_to_come", "suited_combos",
                "offsuit_combos", "total_combos"}
_STR_COLUMNS = {"hand", "hand_a", "hand_b", "context", "category", "draw", "street", "position", "action",
                "entry_position", "source", "assumptions", "dead_cards_case", "bet_fraction"}


@lru_cache(maxsize=None)
def _load(tables_dir: str, name: str) -> tuple[dict, ...]:
    path = Path(tables_dir) / f"{name}.csv"
    if not path.is_file():
        raise ToolInvalidInput(f"table {name} is missing at {path}; run scripts/generate_tables.py")
    with path.open(newline="", encoding="utf-8") as fh:
        raw = list(csv.DictReader(fh))
    rows = []
    for r in raw:
        row: dict = {}
        for k, v in r.items():
            if k in _STR_COLUMNS:
                row[k] = v
            elif v == "":
                row[k] = None
            elif k in _INT_COLUMNS:
                row[k] = int(v)
            else:
                row[k] = float(v)
        rows.append(row)
    return tuple(rows)


class TableStore:
    """Read-only access to the generated CSV tables of one directory (parsed once per process and path)."""

    def __init__(self, tables_dir: Path):
        self.tables_dir = str(Path(tables_dir))

    def rows(self, name: str) -> list[dict]:
        return [dict(r) for r in _load(self.tables_dir, name)]

    def get(self, name: str, **key: object) -> dict | None:
        for r in _load(self.tables_dir, name):
            if all(r[c] == v for c, v in key.items()):
                return dict(r)
        return None


def _hand(text: object, *, allow_rank_pair: bool = False) -> str:
    try:
        return normalize_hand(text, allow_rank_pair=allow_rank_pair)
    except CardError as e:
        raise ToolInvalidInput(str(e)) from None


def _enum(value: object, name: str, allowed: list[str], aliases: dict[str, str] | None = None) -> str:
    if not isinstance(value, str):
        raise ToolInvalidInput(f"{name} must be one of {allowed}")
    key = re.sub(r"[\s-]+", "_", value.strip().lower())
    key = (aliases or {}).get(key, key)
    if key not in allowed:
        raise ToolInvalidInput(f"{name} {value!r} is not valid; use one of {allowed}")
    return key


def _street(value: object, allowed: list[str]) -> str:
    if not isinstance(value, str):
        raise ToolInvalidInput(f"street must be one of {allowed}")
    key = re.sub(r"\s*(->|-|_to_|\s+to\s+)\s*", "->", value.strip().lower())
    if key not in allowed:
        raise ToolInvalidInput(f"street {value!r} is not valid; use one of {allowed}")
    return key


# ---- 1. preflop vs random -------------------------------------------------------------------------

def lookup_preflop_vs_random(store: TableStore, hand: str) -> dict:
    h = _hand(hand)
    row = store.get("preflop_vs_random", hand=h)
    if row is None:
        raise ToolNotFound(f"no preflop_vs_random row for {h}")
    display = {"hand": h, "equity": fmt_pct(row["equity"]), "win": fmt_pct(row["win"]), "tie": fmt_pct(row["tie"]),
               "combos": fmt_int(row["combos"]), "rank": fmt_int(row["rank"]), "total_hands": TOTAL_HANDS,
               "deck_size": DECK_SIZE}
    return ok("lookup_preflop_vs_random", {"hand": h}, f"table:preflop_vs_random#{row_key('preflop_vs_random', row)}",
              display, rows=[row])


# ---- 2. heads-up matchups -------------------------------------------------------------------------

def lookup_headsup_matchup(store: TableStore, hand_a: str, hand_b: str) -> dict:
    a, b = _hand(hand_a), _hand(hand_b)
    rows = store.rows("headsup_matchups")
    stored = next((r for r in rows if r["hand_a"] == a and r["hand_b"] == b), None)
    swapped = False
    if stored is None:
        stored = next((r for r in rows if r["hand_a"] == b and r["hand_b"] == a), None)
        swapped = stored is not None
    if stored is None:
        raise ToolNotFound(f"no stored matchup for {a} vs {b}; use hand_vs_hand for other pairs of hand classes",
                           [f"{r['hand_a']} vs {r['hand_b']}" for r in rows])
    if swapped:
        row = {"hand_a": a, "hand_b": b, "equity_a": stored["equity_b"], "win_a": stored["win_b"],
               "tie": stored["tie"], "win_b": stored["win_a"], "equity_b": stored["equity_a"],
               "n_suit_pairs": stored["n_suit_pairs"]}
    else:
        row = dict(stored)
    display = {"hand_a": a, "hand_b": b, "equity_a": fmt_pct(row["equity_a"]), "equity_b": fmt_pct(row["equity_b"]),
               "win_a": fmt_pct(row["win_a"]), "tie": fmt_pct(row["tie"]), "win_b": fmt_pct(row["win_b"]),
               "n_suit_pairs": fmt_int(row["n_suit_pairs"])}
    out = ok("lookup_headsup_matchup", {"hand_a": a, "hand_b": b},
             f"table:headsup_matchups#{row_key('headsup_matchups', stored)}", display, rows=[row])
    out["swapped"] = swapped
    return out


# ---- 3. hand categories ---------------------------------------------------------------------------

def lookup_hand_category(store: TableStore, context: str, category: str | None = None) -> dict:
    ctx = _enum(context, "context", CONTEXTS,
                {"5-card": "5card", "7-card": "7card", "5_card": "5card", "7_card": "7card", "5": "5card", "7": "7card"})
    inputs: dict = {"context": ctx}
    if category is None:
        rows = [r for r in store.rows("hand_category_probs") if r["context"] == ctx]
        display = {"rows": [{"category": r["category"], "combos": fmt_int(r["combos"]),
                             "probability": fmt_pct(r["probability"])} for r in rows], "deck_size": DECK_SIZE}
        return ok("lookup_hand_category", inputs, f"table:hand_category_probs#{ctx}|*", display, rows=rows)
    cat = _enum(category, "category", HAND_CATEGORIES,
                {"straightflush": "straight_flush", "fullhouse": "full_house", "highcard": "high_card",
                 "twopair": "two_pair", "three_of_a_kind": "trips", "four_of_a_kind": "quads"})
    inputs["category"] = cat
    row = store.get("hand_category_probs", context=ctx, category=cat)
    if row is None:
        raise ToolNotFound(f"no hand_category_probs row for {ctx}|{cat}")
    display = {"context": ctx, "category": cat, "combos": fmt_int(row["combos"]),
               "probability": fmt_pct(row["probability"]), "deck_size": DECK_SIZE}
    return ok("lookup_hand_category", inputs, f"table:hand_category_probs#{row_key('hand_category_probs', row)}",
              display, rows=[row])


# ---- 4. draws -------------------------------------------------------------------------------------

def lookup_draw(store: TableStore, draw: str, street: str) -> dict:
    d = _enum(draw, "draw", DRAWS)
    s = _street(street, STREETS)
    row = store.get("draw_probs", draw=d, street=s)
    if row is None:
        have = [r["street"] for r in store.rows("draw_probs") if r["draw"] == d]
        raise ToolNotFound(f"no draw_probs row for {d} on {s}; {d} exists only for {have}", have)
    display = {"draw": d, "street": s, "outs": fmt_int(row["outs"]),
               "outs_label": f"{fmt_int(row['outs'])} outs", "unseen": fmt_int(row["unseen"]),
               "probability": fmt_pct(row["probability"]), "deck_size": DECK_SIZE}
    return ok("lookup_draw", {"draw": d, "street": s}, f"table:draw_probs#{row_key('draw_probs', row)}", display,
              rows=[row])


# ---- 5. outs to equity ----------------------------------------------------------------------------

def lookup_outs_to_equity(store: TableStore, outs: int, street: str) -> dict:
    n = to_int(outs, "outs", 1, 20)
    s = _street(street, OUTS_STREETS)
    row = store.get("outs_to_equity", outs=n, street=s)
    if row is None:
        raise ToolNotFound(f"no outs_to_equity row for {n} outs on {s}")
    display = {"outs": str(n), "street": s, "exact_probability": fmt_pct(row["exact_probability"]),
               "rule_of_2_4": fmt_pct(row["rule_of_2_4"]), "error_pp": fmt_pp(row["error_pp"])}
    return ok("lookup_outs_to_equity", {"outs": n, "street": s}, f"table:outs_to_equity#{n}|{s}", display, rows=[row])


# ---- 6. pot odds ----------------------------------------------------------------------------------

def lookup_pot_odds(store: TableStore, bet_fraction: object) -> dict:
    f = to_fraction(bet_fraction, "bet_fraction", positive=True)
    key = next((k for k in BET_FRACTIONS if Fraction(k) == f), None)
    if key is None:
        raise ToolNotFound(f"no pot_odds row for bet fraction {fmt_num(f, 4)}; use pot_odds(pot, bet) for other sizes",
                           list(BET_FRACTIONS))
    row = store.get("pot_odds", bet_fraction=key)
    if row is None:
        raise ToolNotFound(f"no pot_odds row for {key}")
    display = {"bet_fraction": key, "bet_size": f"{fmt_num(f * 100, 0)}% of the pot", "pot_odds_ratio": fmt_ratio(row["pot_odds_ratio"]),
               "required_equity": fmt_pct(row["required_equity"]), "mdf": fmt_pct(row["mdf"]),
               "bluff_breakeven": fmt_pct(row["bluff_breakeven"])}
    return ok("lookup_pot_odds", {"bet_fraction": key}, f"table:pot_odds#{key}", display, rows=[row])


# ---- 7. opening ranges ----------------------------------------------------------------------------

def lookup_opening_range(store: TableStore, position: str, hand: str | None = None) -> dict:
    pos = _enum(position, "position", [p.lower() for p in POSITIONS]).upper()
    inputs: dict = {"position": pos}
    if hand is not None:
        h = _hand(hand)
        inputs["hand"] = h
        row = store.get("opening_ranges", position=pos, hand=h)
        if row is None:
            raise ToolNotFound(f"no opening_ranges row for {pos}|{h}")
        display = {"position": pos, "hand": h, "action": row["action"], "combos": fmt_int(row["combos"]),
                   "entry_position": row["entry_position"], "label": OPENING_LABEL,
                   "source": row["source"], "assumptions": row["assumptions"]}
        return ok("lookup_opening_range", inputs, f"table:opening_ranges#{row_key('opening_ranges', row)}", display,
                  rows=[row])
    rows = [r for r in store.rows("opening_ranges") if r["position"] == pos and r["action"] == "open"]
    order = {h: i for i, h in enumerate(canonical_classes())}
    rows.sort(key=lambda r: order[r["hand"]])
    n_combos = sum(r["combos"] for r in rows)
    result = {"hands": [r["hand"] for r in rows], "n_hands": len(rows), "n_combos": n_combos,
              "percent_of_1326": n_combos / 1326, "total_combos": 1326, "label": OPENING_LABEL, "source": rows[0]["source"],
              "assumptions": rows[0]["assumptions"]}
    display = {"position": pos, "label": OPENING_LABEL, "hands": ", ".join(result["hands"]),
               "n_hands": fmt_int(len(rows)), "n_combos": fmt_int(n_combos), "total_combos": TOTAL_COMBOS,
               "percent_of_1326": fmt_pct(Fraction(n_combos, 1326)), "source": result["source"],
               "assumptions": result["assumptions"]}
    return ok("lookup_opening_range", inputs, f"table:opening_ranges#{pos}|*", display, result=result)


# ---- 8. combos ------------------------------------------------------------------------------------

def lookup_combos(store: TableStore, hand: str, dead_cards_case: str = "none") -> dict:
    h = _hand(hand, allow_rank_pair=True)
    case = str(dead_cards_case).strip().lower()
    if case != "none":
        if not (case.startswith("held_") and len(case) == 6 and case[5].upper() in RANKS):
            raise ToolInvalidInput(
                f"dead_cards_case {dead_cards_case!r} is not valid; use none or held_<rank>, e.g. held_A")
        case = "held_" + case[5].upper()
    row = store.get("combos", hand=h, dead_cards_case=case)
    if row is None:
        raise ToolNotFound(f"no combos row for {h}|{case}")
    display = {"hand": h, "dead_cards_case": case, "combos": fmt_int(row["combos"]),
               "total_combos": fmt_int(row["total_combos"]), "probability": fmt_pct(row["probability"]),
               "deck_size": DECK_SIZE, "blockers": BLOCKERS_NOTE}
    if row["suited_combos"] is not None:
        display["suited_combos"] = fmt_int(row["suited_combos"])
        display["offsuit_combos"] = fmt_int(row["offsuit_combos"])
    return ok("lookup_combos", {"hand": h, "dead_cards_case": case}, f"table:combos#{row_key('combos', row)}", display,
              rows=[row])
