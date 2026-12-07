"""Cycle 25 fixes for live run-5 findings (mocked, no API)."""
import pytest

from poker_assistant import gate, router
from poker_assistant.llm import text_response
from poker_assistant.prompts import build_system_prompt
from poker_assistant.session import Session
from poker_assistant.tools.concepts import concept_note
from poker_assistant.tools.registry import DEFAULT_CONCEPTS_FILE, ToolRegistry

from tests.test_agent_gate import make

SYSTEM = build_system_prompt()
FLAT = " ".join(SYSTEM.split())


@pytest.mark.parametrize("text", [
    "Against a 3-bettor's range", "the 3-bettors", "3-betting light", "a 3 bet pot", "4-bet bluffs", "a 3-way pot",
    "he 3bets", "3-bet's size"])
def test_bet_family_labels_are_not_numbers(text):
    assert gate.extract_numbers(text) == []


def test_bare_quantities_next_to_bets_are_still_numbers():
    assert [str(t.value) for t in gate.extract_numbers("he made 3 bets")] == ["3"]
    assert [str(t.value) for t in gate.extract_numbers("3bb open")] == ["3"]


def test_sit007_style_draft_has_no_untraceable_number():
    draft = ("**Answer:** Calling is reasonable in position against the 3-bettor's range, a 3 bet from the button.\n\n"
             "**Assumptions:** 3-bet size unknown.\n\n**Confidence:** medium - depends on villain")
    ctx = gate.GateContext([], ["I held AJs in the CO, opened, got 3-bet by the BTN and called."], SYSTEM,
                           gate.Guard("situation"))
    assert gate.check(draft, ctx).status == "pass"


def test_prompt_says_no_text_or_figures_before_tools_return():
    assert "write no text before the tools return" in FLAT
    assert "3-bet, 4-bet and 6-max are names" in FLAT


def test_update_hand_state_accepts_a_hand_class_and_plain_stack():
    reg = ToolRegistry()
    r = reg.call("update_hand_state", {"action": "CO open, BTN 3-bet, hero called", "hero_cards": "AJs",
                                       "position": "CO", "stack_bb": "100"})
    assert r["ok"] and r["result"]["hand_state"]["hero_hand"] == "AJs" and "hero_cards" not in r["result"]["hand_state"]
    assert reg.call("update_hand_state", {"hero_cards": "QQ"})["result"]["hand_state"] == {"hero_hand": "QQ"}
    assert reg.call("update_hand_state", {"hero_cards": "AsKh"})["result"]["hand_state"] == {"hero_cards": "AsKh"}


def test_update_hand_state_errors_stay_clear():
    reg = ToolRegistry()
    bad = reg.call("update_hand_state", {"stack_bb": "about 100"})
    assert not bad["ok"] and "plain number" in bad["message"]
    assert not reg.call("update_hand_state", {"hero_cards": "As"})["ok"]


def test_headsup_matchup_missing_pair_points_to_hand_vs_hand():
    reg = ToolRegistry()
    err = reg.call("lookup_headsup_matchup", {"hand_a": "AJs", "hand_b": "QQ"})
    assert not err["ok"] and "hand_vs_hand" in err["message"] and err["available"]
    spec = next(d for d in reg.definitions() if d["name"] == "lookup_headsup_matchup")
    assert "hand_vs_hand" in spec["description"]


def test_gate_trace_stores_the_draft_text(tools):
    bad = "**Answer:** Calling needs 77 percent.\n\n**Assumptions:** none\n\n**Confidence:** low - guess"
    good = "**Answer:** It depends on position.\n\n**Assumptions:** none\n\n**Confidence:** low - qualitative"
    agent, _ = make([text_response(bad), text_response(good)], tools)
    agent.ask(Session("s1"), "Should I call?", query_type="situation")
    gates = [r for r in agent.tracer.records if r["type"] == "gate"]
    assert gates[0]["draft"] == bad and gates[0]["untraceable_numbers"] == ["77"]
    assert gates[1]["draft"] == good


def test_ranges_plan_allows_concept_note():
    assert "concept_note" in router.plan("ranges").allowed_tools


@pytest.mark.parametrize("name", ["semi_bluff", "Semi-bluff", "semibluff", "semi bluff"])
def test_semi_bluff_concept_resolves_and_names_both_equities(name):
    r = concept_note(DEFAULT_CONCEPTS_FILE, name)
    text = (r["display"]["definition"] + " " + r["display"]["when_it_matters"]).lower()
    assert r["source"] == "concept:value_bluff_semi_bluff" and "fold equity" in text and "its own equity" in text


def test_position_concept_note_explains_ranges_by_seat():
    r = concept_note(DEFAULT_CONCEPTS_FILE, "position")
    assert "widen toward the button" in r["display"]["when_it_matters"]


@pytest.mark.parametrize("needle", [
    "contains the exact words set mining and implied odds, even when",
    "question about how to play a pocket pair preflop",
    "the Answer line contains the exact word position",
    "equity and fold equity for a semi-bluff: name both",
])
def test_prompt_carries_the_required_term_rules(needle):
    assert needle in FLAT
