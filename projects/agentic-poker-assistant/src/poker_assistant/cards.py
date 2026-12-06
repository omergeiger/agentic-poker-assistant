"""Card and starting-hand parsing and exact combination counting (no table dependency).

Cards are two characters: rank in `AKQJT98765432` (case-insensitive) and suit in `cdhs` (case-insensitive),
normalized to rank upper case and suit lower case (`As`). Hand classes are `AA`, `AKs`, `AKo`; the rank pair
`AK` (suited plus offsuit) is accepted where a caller allows it.
"""
from __future__ import annotations

import re
from itertools import combinations
from math import comb

from .table_spec import RANKS

SUITS = "cdhs"
ALL_CARDS = [r + s for r in RANKS for s in SUITS]
_SEPARATORS = re.compile(r"[\s,;]+")


class CardError(ValueError):
    """Raised for any malformed card, hand or board text; the message is safe to show to the model."""


def parse_card(text: object) -> str:
    if not isinstance(text, str) or len(text.strip()) != 2:
        raise CardError(f"bad card {text!r}: use rank (AKQJT98765432) then suit (cdhs), e.g. As or Td")
    rank, suit = text.strip()[0].upper(), text.strip()[1].lower()
    if rank not in RANKS or suit not in SUITS:
        raise CardError(f"bad card {text!r}: use rank (AKQJT98765432) then suit (cdhs), e.g. As or Td")
    return rank + suit


def parse_cards(value: object, *, allow_empty: bool = False) -> list[str]:
    """Parse `AsKs`, `As Ks`, `As,Ks` or a list of cards into normalized cards; duplicates are rejected."""
    if value is None:
        items: list[str] = []
    elif isinstance(value, str):
        compact = _SEPARATORS.sub("", value)
        if len(compact) % 2:
            raise CardError(f"bad cards {value!r}: each card is two characters, e.g. AsKs or 'As Ks'")
        items = [compact[i:i + 2] for i in range(0, len(compact), 2)]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise CardError(f"bad cards {value!r}: give a string like 'AsKs' or a list like ['As','Ks']")
    cards = [parse_card(c) for c in items]
    if len(set(cards)) != len(cards):
        raise CardError(f"duplicate card in {value!r}")
    if not cards and not allow_empty:
        raise CardError("no cards given")
    return cards


def is_class_text(text: object) -> bool:
    """True when the text looks like a hand class (`AKo`, `QQ`, `T9s`) rather than two specific cards."""
    if not isinstance(text, str):
        return False
    t = re.sub(r"[\s_-]", "", text)
    return bool(re.fullmatch(r"[AKQJT98765432]{2}[so]?", t, re.IGNORECASE))


def normalize_hand(text: object, *, allow_rank_pair: bool = False) -> str:
    """Normalize a hand class: `ako` -> `AKo`, `kaS` -> `AKs`, `a k` -> `AK` (rank pair, only when allowed)."""
    if not isinstance(text, str):
        raise CardError(f"bad hand {text!r}: use a class like AKs, AKo or AA")
    t = re.sub(r"[\s_-]", "", text)
    m = re.fullmatch(r"([AKQJT98765432])([AKQJT98765432])([so]?)", t, re.IGNORECASE)
    if not m:
        raise CardError(f"bad hand {text!r}: use a class like AKs, AKo or AA")
    r1, r2, suffix = m.group(1).upper(), m.group(2).upper(), m.group(3).lower()
    if RANKS.index(r1) > RANKS.index(r2):
        r1, r2 = r2, r1
    if r1 == r2:
        if suffix:
            raise CardError(f"bad hand {text!r}: a pair has no s or o suffix (use {r1 + r2})")
        return r1 + r2
    if not suffix:
        if allow_rank_pair:
            return r1 + r2
        raise CardError(f"bad hand {text!r}: add s (suited) or o (offsuit), e.g. {r1 + r2}s")
    return r1 + r2 + suffix


def class_cards(hand: str) -> list[tuple[str, str]]:
    """All concrete two-card combos of a normalized class or rank pair (AA 6, AKs 4, AKo 12, AK 16)."""
    r1, r2 = hand[0], hand[1]
    kind = hand[2] if len(hand) == 3 else ("p" if r1 == r2 else "a")
    out: list[tuple[str, str]] = []
    if r1 == r2:
        return [(r1 + a, r1 + b) for a, b in combinations(SUITS, 2)]
    for s1 in SUITS:
        for s2 in SUITS:
            suited = s1 == s2
            if kind == "s" and not suited:
                continue
            if kind == "o" and suited:
                continue
            out.append((r1 + s1, r2 + s2))
    return out


def count_combos(hand: str, dead: list[str]) -> dict:
    """Exact combos of `hand` (class or rank pair) with `dead` cards removed, plus the remaining-deck total."""
    dead_set = set(dead)
    live = [c for c in class_cards(hand) if c[0] not in dead_set and c[1] not in dead_set]
    pair = hand[0] == hand[1]
    suited = None if pair else sum(1 for a, b in live if a[1] == b[1])
    offsuit = None if pair else len(live) - suited
    return {"combos": len(live), "suited_combos": suited, "offsuit_combos": offsuit,
            "total_combos": comb(52 - len(dead_set), 2)}
