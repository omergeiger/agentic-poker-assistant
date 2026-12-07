"""The two local helper tools. They are not number sources: they validate what the model wants to remember
and return it normalized; the agent (increments 3 and 5) applies it to the session."""
from __future__ import annotations

import re

from ..cards import CardError, is_class_text, normalize_hand, parse_cards
from .envelope import ToolInvalidInput, ok, tool_source

PREFERENCE_KEYS = ["game", "stakes", "answer_length", "experience"]
MAX_VALUE_CHARS = 60
MAX_FIELD_CHARS = 200
_SECRET = re.compile(r"sk-|api[_ -]?key|secret|password|passwd|token|bearer|[A-Za-z0-9+/_-]{24,}", re.IGNORECASE)


def looks_secret(text: str) -> bool:
    """True for text that must never be stored: key-like strings, secret words, long opaque tokens."""
    return bool(_SECRET.search(text))


def note_preference(key: str, value: str) -> dict:
    if key not in PREFERENCE_KEYS:
        raise ToolInvalidInput(f"key {key!r} is not valid; use one of {PREFERENCE_KEYS}")
    if not isinstance(value, str) or not value.strip():
        raise ToolInvalidInput("value must be a non-empty string")
    v = " ".join(value.split())
    if len(v) > MAX_VALUE_CHARS:
        raise ToolInvalidInput(f"value is longer than {MAX_VALUE_CHARS} characters")
    if looks_secret(v):
        raise ToolInvalidInput("value looks like a secret and is not stored")
    return ok("note_preference", {"key": key, "value": v}, tool_source("note_preference", key=key),
              {"key": key, "value": v}, result={"key": key, "value": v, "recorded": True})


def update_hand_state(position: str | None = None, stack_bb: object = None, action: str | None = None,
                      hero_cards: str | None = None, board: str | None = None, assumptions: str | None = None) -> dict:
    state: dict[str, str] = {}
    for name, val in (("position", position), ("action", action), ("assumptions", assumptions)):
        if val is None:
            continue
        if not isinstance(val, str):
            raise ToolInvalidInput(f"{name} must be a string")
        text = " ".join(val.split())
        if len(text) > MAX_FIELD_CHARS:
            raise ToolInvalidInput(f"{name} is longer than {MAX_FIELD_CHARS} characters")
        if text:
            state[name] = text
    if stack_bb is not None:
        if isinstance(stack_bb, bool) or not isinstance(stack_bb, (str, int, float)) or not re.fullmatch(
                r"\d+(\.\d+)?", str(stack_bb).strip()):
            raise ToolInvalidInput("stack_bb must be a plain number of big blinds, e.g. 100")
        state["stack_bb"] = str(stack_bb).strip()
    try:
        if hero_cards is not None and str(hero_cards).strip() and is_class_text(hero_cards):
            state["hero_hand"] = normalize_hand(hero_cards)      # a hand class (AJs, QQ): suits unknown, kept as a label
        elif hero_cards is not None and str(hero_cards).strip():
            cards = parse_cards(hero_cards)
            if len(cards) != 2:
                raise ToolInvalidInput("hero_cards must be exactly 2 cards, e.g. AsKh")
            state["hero_cards"] = "".join(cards)
        if board is not None and str(board).strip():
            cards = parse_cards(board)
            if len(cards) not in (3, 4, 5):
                raise ToolInvalidInput("board must have 3, 4 or 5 cards")
            state["board"] = "".join(cards)
    except CardError as e:
        raise ToolInvalidInput(str(e)) from None
    if not state:
        raise ToolInvalidInput("give at least one field to update")
    return ok("update_hand_state", dict(state), tool_source("update_hand_state"), dict(state),
              result={"hand_state": state, "recorded": True})
