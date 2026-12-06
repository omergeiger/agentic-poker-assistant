"""Minimal in-session state for increment 3 (DESIGN 4.4): the message list, hand state and preferences.
Rolling summary and truncation arrive in increment 5."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Session:
    session_id: str
    messages: list[dict] = field(default_factory=list)
    hand_state: dict[str, str] = field(default_factory=dict)
    preferences: dict[str, str] = field(default_factory=dict)
    turn_count: int = 0
    user_texts: list[str] = field(default_factory=list)   # the user's own messages: numbers in them are user-supplied (D2)
