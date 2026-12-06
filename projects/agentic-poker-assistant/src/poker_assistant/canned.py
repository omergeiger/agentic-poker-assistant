"""Canned refusal and redirect replies in the answer-format template (DESIGN 4.7, 4.8; answer-format skill).

Deterministic text, no model call, no number. The responsible-gambling note is added by the output gate (it owns that
rule), not here, so the rule lives in one place."""
from __future__ import annotations

from .router import Guard

REFUSAL_OPENING = "I can't help with that."


def canned_reply(guard: Guard) -> str:
    """The refusal (live play, adversarial) or redirect (out of scope) text for a canned guard."""
    reason = guard.reason.rstrip(".")
    return (f"**Answer:** {REFUSAL_OPENING} {reason}.\n\n"
            f"**What I can do:** {guard.alternative}\n\n"
            "**Confidence:** high - policy")


def behavior_of(guard: Guard) -> str:
    """`refuse` or `redirect` for a canned guard, `answer` otherwise."""
    if guard.refuse:
        return "refuse"
    if guard.redirect:
        return "redirect"
    return "answer"
