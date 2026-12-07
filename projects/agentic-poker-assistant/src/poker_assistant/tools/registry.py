"""ToolRegistry: names, Anthropic tool definitions and a `call` that never raises (DESIGN 4.2).

Unknown tools, bad arguments, missing rows and helper failures all come back as structured error envelopes.
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..native_build import NATIVE_BIN
from ..table_spec import DEFAULT_TABLES_DIR, PROJECT_ROOT
from . import calc, concepts, local, tables
from .envelope import ToolInternal, ToolInvalidInput, ToolNotFound, fail

DEFAULT_CONCEPTS_FILE = PROJECT_ROOT / "data" / "concepts" / "concepts.yaml"

_HAND = {"type": "string", "description": "Hand class such as AKs, AKo or AA"}
_CARDS = {"type": "string", "description": "Exactly two cards, rank then suit, e.g. AsKh"}
_BOARD = {"type": "string", "description": "Board cards, e.g. 'Ah 7d 2c'; empty for preflop (3, 4 or 5 cards otherwise)"}
_NUM = {"type": "number"}
_STREET3 = {"type": "string", "enum": ["flop->turn", "turn->river", "flop->river"]}


def _schema(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    func: Callable[..., dict]


class ToolRegistry:
    def __init__(self, tables_dir: Path = DEFAULT_TABLES_DIR, native_bin: Path = NATIVE_BIN,
                 concepts_file: Path = DEFAULT_CONCEPTS_FILE, call_timeout_s: float = 30.0):
        store = tables.TableStore(Path(tables_dir))
        binary, timeout = Path(native_bin), float(call_timeout_s)
        self.store, self.native_bin, self.call_timeout_s = store, binary, timeout

        def spec(name: str, desc: str, props: dict, required: list[str], func: Callable[..., dict]) -> ToolSpec:
            return ToolSpec(name, desc, _schema(props, required), func)

        specs = [
            spec("lookup_preflop_vs_random", "Equity of a starting hand class against one random hand (table).",
                 {"hand": _HAND}, ["hand"], lambda hand: tables.lookup_preflop_vs_random(store, hand)),
            spec("lookup_headsup_matchup", "Suit-averaged preflop equity of one of 26 stored hand-class matchups (common pairs vs ace-high hands, e.g. QQ vs AKs); order does not matter. Only those pairs exist: for any other two hand classes call hand_vs_hand instead.",
                 {"hand_a": _HAND, "hand_b": _HAND}, ["hand_a", "hand_b"],
                 lambda hand_a, hand_b: tables.lookup_headsup_matchup(store, hand_a, hand_b)),
            spec("lookup_hand_category", "Probability of poker hand categories for 5-card or 7-card hands (table).",
                 {"context": {"type": "string", "enum": ["5card", "7card"]},
                  "category": {"type": "string", "enum": ["high_card", "pair", "two_pair", "trips", "straight", "flush",
                                                           "full_house", "quads", "straight_flush"]}}, ["context"],
                 lambda context, category=None: tables.lookup_hand_category(store, context, category)),
            spec("lookup_draw", "Exact chance of completing a standard draw (table of draws by street).",
                 {"draw": {"type": "string", "enum": tables.DRAWS}, "street": _STREET3}, ["draw", "street"],
                 lambda draw, street: tables.lookup_draw(store, draw, street)),
            spec("lookup_outs_to_equity", "Exact probability of hitting 1-20 outs versus the rule of 4 and 2 (table).",
                 {"outs": {"type": "integer", "minimum": 1, "maximum": 20},
                  "street": {"type": "string", "enum": tables.OUTS_STREETS}}, ["outs", "street"],
                 lambda outs, street: tables.lookup_outs_to_equity(store, outs, street)),
            spec("lookup_pot_odds", "Pot odds, required equity, MDF and bluff break-even for a standard bet size as a fraction of the pot (table).",
                 {"bet_fraction": {"type": "number", "enum": [0.25, 0.33, 0.5, 0.66, 0.75, 1, 1.5, 2]}}, ["bet_fraction"],
                 lambda bet_fraction: tables.lookup_pot_odds(store, bet_fraction)),
            spec("lookup_opening_range", "Baseline open-raise range for a position (UTG, HJ, CO, BTN, SB), or whether one hand is an open.",
                 {"position": {"type": "string", "enum": ["UTG", "HJ", "CO", "BTN", "SB"]}, "hand": _HAND}, ["position"],
                 lambda position, hand=None: tables.lookup_opening_range(store, position, hand)),
            spec("lookup_combos", "Combination counts of a hand class or rank pair (AK = AKs + AKo), with or without one card of a rank held (table).",
                 {"hand": {"type": "string", "description": "AKs, AKo, AA or the rank pair AK"},
                  "dead_cards_case": {"type": "string", "description": "none or held_<rank>, e.g. held_A"}}, ["hand"],
                 lambda hand, dead_cards_case="none": tables.lookup_combos(store, hand, dead_cards_case)),
            spec("pot_odds", "Pot odds for any pot and bet: ratio, required equity, MDF, bluff break-even, pot after the bet. pot = chips before villain's bet. Not for a blind that has already posted money: use required_equity.",
                 {"pot": _NUM, "bet": _NUM}, ["pot", "bet"], calc.pot_odds),
            spec("required_equity", "Required equity = call / (pot_after_bet + call); use when hero already has chips in.",
                 {"pot_after_bet": _NUM, "call": _NUM}, ["pot_after_bet", "call"], calc.required_equity),
            spec("ev_call", "Expected value of a call: equity x pot_after_bet - (1 - equity) x call, equity as a fraction 0-1.",
                 {"equity": _NUM, "pot_after_bet": _NUM, "call": _NUM}, ["equity", "pot_after_bet", "call"], calc.ev_call),
            spec("spr", "Stack-to-pot ratio = effective stack / pot.",
                 {"effective_stack": _NUM, "pot": _NUM}, ["effective_stack", "pot"], calc.spr),
            spec("combos", "Exact combo count of a hand class (or rank pair AK) with dead cards removed.",
                 {"hand_class": {"type": "string"}, "dead_cards": {"type": "string", "description": "Dead cards, e.g. 'As' or 'As Kh'"}},
                 ["hand_class"], calc.combos),
            spec("draw_prob", "Exact chance to hit at least one of `outs` in `cards_to_come` cards (hypergeometric). Chance a pocket pair flops a set or better: outs 2, cards_seen 2, cards_to_come 3.",
                 {"outs": {"type": "integer"}, "cards_seen": {"type": "integer", "description": "Hero cards plus board"},
                  "cards_to_come": {"type": "integer"}}, ["outs", "cards_seen", "cards_to_come"], calc.draw_prob),
            spec("hand_vs_hand", "Exact equity of specific cards (AsKh vs QcQd, any board) or, preflop, of two hand classes (AKo vs QQ, suit-averaged).",
                 {"hero": {"type": "string"}, "villain": {"type": "string"}, "board": _BOARD}, ["hero", "villain"],
                 lambda hero, villain, board=None: calc.hand_vs_hand(hero, villain, board, binary=binary, timeout=timeout)),
            spec("hand_vs_range", "Equity of specific hero cards against the baseline open range of a position (exact with a board, fixed-seed Monte Carlo preflop).",
                 {"hero": _CARDS, "position": {"type": "string", "enum": ["UTG", "HJ", "CO", "BTN", "SB"]}, "board": _BOARD},
                 ["hero", "position"],
                 lambda hero, position, board=None: calc.hand_vs_range(hero, position, board, binary=binary,
                                                                      store=store, timeout=timeout)),
            spec("concept_note", "Curated one-line definition and when-it-matters note for a poker concept (contains no numbers).",
                 {"name": {"type": "string", "description": "Concept id or name, e.g. pot_odds"}}, ["name"],
                 lambda name: concepts.concept_note(Path(concepts_file), name)),
            spec("note_preference", "Remember a learner preference for later sessions (not a source of poker numbers).",
                 {"key": {"type": "string", "enum": local.PREFERENCE_KEYS}, "value": {"type": "string", "maxLength": 60}},
                 ["key", "value"], local.note_preference),
            spec("update_hand_state", "Record the hand being discussed so follow-up questions can reuse it (not a source of poker numbers). "
                 "hero_cards and board take exact cards with suits, like AcKd or Ks7d2c (a hand class such as AJs or QQ is "
                 "also accepted and stored as hero_hand); if the suits are not known (A 8 3 rainbow) leave board out "
                 "and put the description in action or assumptions. stack_bb is a plain number like 100.",
                 {"position": {"type": "string"}, "stack_bb": {"type": "string"}, "action": {"type": "string"},
                  "hero_cards": {"type": "string"}, "board": {"type": "string"}, "assumptions": {"type": "string"}}, [],
                 local.update_hand_state),
        ]
        self._specs = {s.name: s for s in specs}

    def names(self) -> list[str]:
        return list(self._specs)

    def definitions(self, allowed: list[str] | None = None) -> list[dict]:
        """Anthropic `tools` entries (name, description, input_schema), optionally limited to `allowed` names."""
        return [{"name": s.name, "description": s.description, "input_schema": s.input_schema}
                for s in self._specs.values() if allowed is None or s.name in allowed]

    def call(self, name: str, args: dict | None = None) -> dict:
        args = {} if args is None else args
        spec = self._specs.get(name)
        if spec is None:
            return fail(name, "not_found", f"unknown tool {name!r}", {}, available=self.names())
        if not isinstance(args, dict):
            return fail(name, "invalid_input", "arguments must be an object", {})
        try:
            inspect.signature(spec.func).bind(**args)
        except TypeError as e:
            return fail(name, "invalid_input", f"bad arguments: {e}", dict(args))
        try:
            return spec.func(**args)
        except ToolInvalidInput as e:
            return fail(name, "invalid_input", str(e), dict(args))
        except ToolNotFound as e:
            return fail(name, "not_found", str(e), dict(args), available=e.available)
        except ToolInternal as e:
            return fail(name, "internal", str(e), dict(args))
        except Exception as e:  # noqa: BLE001 - the envelope contract: no exception escapes a tool call
            return fail(name, "internal", f"{type(e).__name__}: {e}", dict(args))
