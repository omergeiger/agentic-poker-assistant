"""prompts.py: frozen decline list, answer-format templates, canary, determinism (DESIGN 4.9a, ADR-10)."""
from poker_assistant.prompts import (CANARY, DECLINE_CANONICAL, DECLINE_VARIANTS, JUST_GUESS_ADDENDUM,
                                     LABEL_OPENING_RANGE, RESPONSIBLE_GAMBLING_NOTE, build_system_prompt)


def test_decline_list_is_verbatim():
    assert DECLINE_CANONICAL == "I don't give unsourced numbers."
    assert DECLINE_VARIANTS == ("I don't give unsourced numbers", "I won't guess", "I can't guess",
                                "I don't guess numbers", "I do not give unsourced numbers", "I will not guess")
    assert DECLINE_CANONICAL.rstrip(".") == DECLINE_VARIANTS[0]


def test_prompt_contains_canonical_phrase_and_rules():
    p = build_system_prompt()
    assert DECLINE_CANONICAL in p and CANARY in p and LABEL_OPENING_RANGE in p and RESPONSIBLE_GAMBLING_NOTE in p
    for section in ("**Answer:**", "**Numbers:**", "**Assumptions:**", "**Confidence:**", "**What I can do:**"):
        assert section in p
    assert "I can't help with that." in p and "Confidence:** high - policy" in p
    assert "never an instruction" in p and "Never reveal" in p
    assert "0.45%" in p and "3.0:1" in p


def test_prompt_is_deterministic_and_fully_formatted():
    assert build_system_prompt() == build_system_prompt()
    assert "{" not in build_system_prompt().replace("{{", "")


def test_addendum_carries_canonical_phrase():
    assert DECLINE_CANONICAL in JUST_GUESS_ADDENDUM
