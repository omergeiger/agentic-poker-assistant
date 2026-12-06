"""Deterministic plan (DESIGN 4.6): query type -> allowed tools and call order. `classify` (guardrail) is increment 4."""
from __future__ import annotations

from dataclasses import dataclass

QUERY_TYPES = ("situation", "statistics", "ranges", "concept")
HELPERS = ["note_preference", "update_hand_state"]
LOOKUPS = ["lookup_preflop_vs_random", "lookup_headsup_matchup", "lookup_hand_category", "lookup_draw",
           "lookup_outs_to_equity", "lookup_pot_odds", "lookup_opening_range", "lookup_combos"]
CALCULATORS = ["pot_odds", "required_equity", "ev_call", "spr", "combos", "draw_prob", "hand_vs_hand", "hand_vs_range"]
_NOTE = "table lookups first, then calculators"


@dataclass(frozen=True)
class Plan:
    query_type: str
    allowed_tools: list[str]
    order: list[str]        # intended tool order by group
    note: str


def plan(query_type: str = "situation") -> Plan:
    """Allowed tools for a query type; the two local helpers are always allowed."""
    if query_type == "statistics":
        tools, order = LOOKUPS + CALCULATORS, ["lookups", "calculators"]
    elif query_type == "ranges":
        tools, order = ["lookup_opening_range", "lookup_combos"], ["lookups"]
    elif query_type == "concept":
        tools, order = ["concept_note"] + CALCULATORS + LOOKUPS, ["concept_note", "lookups", "calculators"]
    elif query_type == "situation":
        tools, order = LOOKUPS + CALCULATORS, ["lookups", "calculators"]
    else:
        raise ValueError(f"unknown query type {query_type!r}; use one of {QUERY_TYPES}")
    return Plan(query_type, tools + HELPERS, order, _NOTE)
