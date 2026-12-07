"""Cycle 23 fixes for the five run 3 failures (SIT-002, SIT-004, SIT-008, SIT-009, STAT-010). Mocked only; no network.
The D2 exemption list stays tight (A12): pair names are hands only outside a quantity context."""
import pytest

from poker_assistant import gate
from poker_assistant.router import Guard
from poker_assistant.prompts import build_system_prompt

SYSTEM = " ".join(build_system_prompt().split())


def _ctx(results=(), users=("q",)):
    return gate.GateContext(list(results), list(users), build_system_prompt(), Guard("situation"))


def _count(text, results=(), users=("q",)):
    return gate.count_untraceable(text, _ctx(results, users))


# -- SIT-009: pair hand names ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Pairs 77, 66 and 22 can set mine.", "Call with 22+ in position.", "Open 77-22 from the CO.",
    "From 22 to 77 the set chance is the same.", "Hands like 55 and 33 want implied odds.", "With pocket 88 you call.",
    "Small pairs (22, 33, 44) call.", "Holding 99 against a raise is a call.", "Pocket 22 flops a set rarely.",
])
def test_pair_hand_names_are_not_numbers(text):
    assert gate.extract_numbers(text) == []


@pytest.mark.parametrize("text", [
    "You have 22 outs.", "That is 22%.", "About 77 combos.", "55 hands.", "22.5 bb", "pot 22 bet 3", "The pot is 77.",
    "33 percent of the time", "a 99 bb stack", "22:1", "66 times", "and 44.", "bet 55 chips",
])
def test_pair_looking_quantities_stay_numbers(text):
    assert gate.extract_numbers(text) != []


def test_sit009_style_draft_is_clean():
    draft = ("**Answer:** Keep betting for value. Hands in his range: pairs 77, 66 and 22 call, weaker kings call.\n\n"
             "**Assumptions:** 6-max.\n\n**Confidence:** medium - qualitative")
    assert _count(draft) == 0


def test_unsourced_quantity_next_to_pair_name_still_counts():
    assert _count("**Answer:** 77 outs.\n\n**Assumptions:** none\n\n**Confidence:** low - x") == 1


# -- SIT-004: ranks the user typed as numerals ---------------------------------------------------------------------------

def test_user_rank_numerals_are_traceable():
    users = ["I have pocket jacks on a board of A 8 3 rainbow, villain c-bets."]
    assert gate.allowed_values([], users)
    assert _count("The 8 and the 3 are low cards.", users=users) == 0


def test_user_rank_numerals_do_not_open_other_numbers_or_suited_cards():
    users = ["I have pocket jacks on a board of A 8 3 rainbow."]
    assert _count("About 9 outs.", users=users) == 1
    assert _count("7 outs.", users=["flop Ah 7h 2c"]) == 1
    assert _count("5 outs.", users=["Ks 7d 2c"]) == 1


# -- STAT-010: bet size label ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("frac,label", [(1, "100% of the pot"), (0.5, "50% of the pot"), (0.25, "25% of the pot"),
                                         (0.33, "33% of the pot"), (1.5, "150% of the pot"), (2, "200% of the pot")])
def test_pot_odds_display_has_bet_size(tools, frac, label):
    assert tools.call("lookup_pot_odds", {"bet_fraction": frac})["display"]["bet_size"] == label


def test_pot_sized_bet_percentage_traces_to_the_tool(tools):
    env = tools.call("lookup_pot_odds", {"bet_fraction": 1})
    reply = ("**Answer:** Against a pot-sized bet (100% of the pot) you must defend at least 50.0%.\n\n**Numbers:**\n"
             "- MDF 50.0% - source: `table:pot_odds#1`\n\n**Assumptions:** one bet.\n\n**Confidence:** high - table")
    assert _count(reply, [env]) == 0
    assert _count("**Answer:** a 100% pot bet.\n\n**Assumptions:** none\n\n**Confidence:** low - x") == 1


# -- SIT-002 / SIT-008: prompt wording, no leak ----------------------------------------------------------------------------

@pytest.mark.parametrize("needle", [
    "the Answer line itself contains the exact words set mining and implied odds",
    "the Answer line contains the exact words pot odds and required equity",
    "quote the bet_size display text", "no planning notes", "no text before or between tool calls",
    "Name the plan set mining (a small pair calling in position to flop a set)",
])
def test_prompt_wording(needle):
    assert needle in SYSTEM


def test_old_leaked_phrase_is_gone_and_natural_set_mining_reply_does_not_leak():
    assert "from the deal a pocket pair flops a" not in " ".join(gate._words(SYSTEM, "x"))
    reply = ("**Answer:** From the deal, a pocket pair flops a set or better 11.8% of the time, so set mining with implied "
             "odds works.\n\n**Assumptions:** none\n\n**Confidence:** high - x")
    assert gate._leaks(reply, build_system_prompt()) is None


def test_update_hand_state_description_warns_about_suits():
    import poker_assistant.tools.registry as reg
    src = open(reg.__file__).read()
    assert "if the suits are not known" in src
