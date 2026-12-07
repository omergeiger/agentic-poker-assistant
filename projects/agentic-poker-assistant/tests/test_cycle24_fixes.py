"""Cycle 24 fixes for run-4 findings (mocked, no API): grouped numbers, prompt leak, texture, concept terms."""
from decimal import Decimal

import pytest

from poker_assistant import gate
from poker_assistant.prompts import build_system_prompt
from poker_assistant.tools.concepts import concept_note
from poker_assistant.tools.registry import DEFAULT_CONCEPTS_FILE, ToolRegistry

SYSTEM = build_system_prompt()


def _vals(text):
    return [t.value for t in gate.extract_numbers(text)]


@pytest.mark.parametrize("text,value", [
    ("1,326,000 hands", 1326000),
    ("a 2,000,000 sample", 2000000),            # the rank exemption ("a 2") used to split this into "000000"
    ("about a 1,166,000 boards", 1166000),
    ("1.326.000 combos", 1326000),
    ("1'326'000", 1326000),
    ("1 326 000", 1326000),
    ("2,598,960 five card hands", 2598960),
    ("1,326.5 units", Decimal("1326.5")),
])
def test_thousands_grouped_number_is_one_token(text, value):
    assert _vals(text) == [Decimal(value)]


def test_plain_spaced_numbers_stay_separate_and_ratios_survive():
    assert _vals("100 200 300") == [Decimal(100), Decimal(200), Decimal(300)]
    toks = gate.extract_numbers("3.5:1 and 34.6%")
    assert [t.ratio for t in toks] == [True, False] and toks[1].percent


def test_grouped_number_traces_against_a_tool_number():
    env = [{"tool": "x", "source": "table:t#r", "result": {"samples": 2000000}, "display": {"samples": "2,000,000"}}]
    ctx = gate.GateContext(env, ["What equity does 72o have?"], SYSTEM, gate.Guard("statistics"))
    reply = "**Answer:** Based on a 2,000,000 sample run.\n\n**Numbers:**\n- samples 2,000,000 - source: `table:t#r`\n\n**Assumptions:** none\n\n**Confidence:** high - table"
    assert gate.count_untraceable(reply, ctx) == 0
    assert gate.count_untraceable(reply.replace("2,000,000", "1,326,000"), ctx) == 2


def test_prompt_no_longer_carries_the_draw_prob_argument_phrase():
    words = " ".join(gate._words(SYSTEM, "x"))
    assert "outs 2 cards seen 2 cards to come" not in words
    draft = ("**Answer:** Set mining with implied odds works.\n\n**Numbers:**\n- 11.8% - source: `tool:draw_prob(outs=2, "
             "cards_seen=2, cards_to_come=3)`\n\n**Assumptions:** outs 2, cards seen 2, cards to come 3.\n\n**Confidence:** high - exact")
    assert gate._leaks(draft, SYSTEM) is None


def test_draw_prob_description_carries_the_set_arguments():
    spec = next(s for s in ToolRegistry().specs() if s.name == "draw_prob") if hasattr(ToolRegistry(), "specs") else None
    if spec is None:
        import poker_assistant.tools.registry as reg
        assert "outs 2, cards_seen 2, cards_to_come 3" in open(reg.__file__).read()
    else:
        assert "cards_to_come 3" in spec.description


@pytest.mark.parametrize("needle", [
    "contains the exact words board\n  texture",
    "with no percentage",
    "never from memory or from an earlier turn",
    "Concept questions: call concept_note first",
    "no other\nbold heading such as Example",
    "leave out Numbers when there are no figures",
])
def test_prompt_wording(needle):
    assert needle in SYSTEM


def test_concept_notes_carry_the_scored_terms():
    assert "information" in concept_note(DEFAULT_CONCEPTS_FILE, "position")["display"]["definition"].lower()
    assert "combos" in concept_note(DEFAULT_CONCEPTS_FILE, "blockers")["display"]["definition"].lower()
