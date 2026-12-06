"""Shared specification of the statistics tables (DESIGN section 5): headers, key columns, row counts.

Used by the generator, the validators and the reference check so that all three agree on the schema.
"""
from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TABLES_DIR = PROJECT_ROOT / "data" / "tables"
DEFAULT_SOURCE_DIR = PROJECT_ROOT / "data" / "source"

RANKS = "AKQJT98765432"
POSITIONS = ["UTG", "HJ", "CO", "BTN", "SB"]
NESTED_POSITIONS = ["UTG", "HJ", "CO", "BTN"]
STREETS = ["flop->turn", "turn->river", "flop->river"]
HAND_CATEGORIES = [
    "high_card", "pair", "two_pair", "trips", "straight", "flush", "full_house", "quads", "straight_flush",
]
BET_FRACTIONS = ["0.25", "0.33", "0.5", "0.66", "0.75", "1", "1.5", "2"]

# Table order is the generation order and the MANIFEST order.
TABLE_ORDER = [
    "preflop_vs_random",
    "headsup_matchups",
    "hand_category_probs",
    "draw_probs",
    "outs_to_equity",
    "pot_odds",
    "opening_ranges",
    "combos",
]

HEADERS: dict[str, list[str]] = {
    "preflop_vs_random": ["hand", "equity", "win", "tie", "combos", "rank", "trials", "std_error"],
    "headsup_matchups": ["hand_a", "hand_b", "equity_a", "win_a", "tie", "win_b", "equity_b", "n_suit_pairs"],
    "hand_category_probs": ["context", "category", "combos", "probability"],
    "draw_probs": ["draw", "street", "outs", "unseen", "cards_to_come", "probability"],
    "outs_to_equity": ["outs", "street", "exact_probability", "rule_of_2_4", "error_pp"],
    "pot_odds": ["bet_fraction", "pot_odds_ratio", "required_equity", "mdf", "bluff_breakeven"],
    "opening_ranges": ["position", "hand", "action", "combos", "entry_position", "source", "assumptions"],
    "combos": ["hand", "dead_cards_case", "combos", "suited_combos", "offsuit_combos", "total_combos", "probability"],
}

# Row key = key columns joined with "|" (e.g. draw_probs#flush_draw|flop->river).
KEY_COLUMNS: dict[str, list[str]] = {
    "preflop_vs_random": ["hand"],
    "headsup_matchups": ["hand_a", "hand_b"],
    "hand_category_probs": ["context", "category"],
    "draw_probs": ["draw", "street"],
    "outs_to_equity": ["outs", "street"],
    "pot_odds": ["bet_fraction"],
    "opening_ranges": ["position", "hand"],
    "combos": ["hand", "dead_cards_case"],
}

EXPECTED_ROWS: dict[str, int] = {
    "preflop_vs_random": 169,
    "headsup_matchups": 26,
    "hand_category_probs": 18,
    "draw_probs": 25,
    "outs_to_equity": 40,
    "pot_odds": 8,
    "opening_ranges": 845,
    "combos": 3458,
}

# Columns holding probabilities (fractions that must lie in [0, 1]).
PROB_COLUMNS: dict[str, list[str]] = {
    "preflop_vs_random": ["equity", "win", "tie", "std_error"],
    "headsup_matchups": ["equity_a", "win_a", "tie", "win_b", "equity_b"],
    "hand_category_probs": ["probability"],
    "draw_probs": ["probability"],
    "outs_to_equity": ["exact_probability", "rule_of_2_4"],
    "pot_odds": ["required_equity", "mdf", "bluff_breakeven"],
    "opening_ranges": [],
    "combos": ["probability"],
}


def row_key(table: str, row: dict) -> str:
    return "|".join(str(row[c]) for c in KEY_COLUMNS[table])


def canonical_classes() -> list[str]:
    """The 169 canonical starting-hand classes in a fixed order (AA, AKs, AKo, AQs, ... 22)."""
    out: list[str] = []
    for i, hi in enumerate(RANKS):
        for lo in RANKS[i:]:
            if hi == lo:
                out.append(hi + lo)
            else:
                out.append(hi + lo + "s")
                out.append(hi + lo + "o")
    return out


def class_combos(hand: str) -> int:
    if hand[0] == hand[1]:
        return 6
    return 4 if hand[2] == "s" else 12
