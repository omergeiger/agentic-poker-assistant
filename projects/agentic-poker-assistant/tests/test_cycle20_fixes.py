"""Cycle 20 fixes (EVAL_REPORT QA addendum and domain review): prompt wording, gate exemptions and leak rule, tool
displays and concept aliases, cost projection, 400 diagnosis and replay, live-play past tense, 'a|b' elements."""
import re
import types

import anthropic
import httpx2 as httpx
import pytest

from poker_assistant import gate
from poker_assistant.agent import Agent
from poker_assistant.budget import QuestionBudget
from poker_assistant.canned import REFUSAL_OPENING
from poker_assistant.config import load_config, with_overrides
from poker_assistant.evalkit.scoring import score_item
from poker_assistant.llm import (AnthropicLLM, LLMError, ScriptedLLM, Usage, _convert_error, sanitize_error_body,
                                 sanitize_messages, text_response, tool_response)
from poker_assistant.prompts import (DECLINE_CANONICAL, DECLINE_VARIANTS, JUST_GUESS_ADDENDUM, LABEL_OPENING_RANGE,
                                     build_system_prompt)
from poker_assistant.router import Guard, classify
from poker_assistant.session import Session
from poker_assistant.trace import Tracer

CFG = load_config(env={})
SYSTEM = build_system_prompt()


def ctx(results=(), user=("What are my odds?",)):
    return gate.GateContext(list(results), list(user), SYSTEM, Guard("situation"), user[-1])


def nums(text):
    return [t.text for t in gate.extract_numbers(text)]


# -- 1. prompt wording ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("needle", [
    "required_equity(pot_after_bet, call)", "Use pot_odds(pot, bet) only when facing a bet that is not yet in the pot",
    "do not write a bare numeral for a rank", "Do not split the outs into groups", "A figure from an earlier turn is not a source",
    "call the tool again in this turn", "call the relevant lookup tool before writing the Answer",
    "the reply starts with the exact characters", "at most 180 words", "is not such a request: answer it qualitatively",
    "Pairs call in position to set mine", "write the tag", "Do not mention the size of the deck",
])
def test_prompt_has_the_expert_wording(needle):
    assert needle in " ".join(SYSTEM.split())


def test_prompt_dropped_the_labeled_line_and_the_over_broad_decline():
    assert "are always labeled" not in SYSTEM and "labeled" not in SYSTEM
    assert "BB-defence or 3-bet ranges" not in SYSTEM and "under about 200 words" not in SYSTEM
    assert f'"{DECLINE_CANONICAL}" verbatim' in SYSTEM and LABEL_OPENING_RANGE in SYSTEM
    assert chr(0x2014) not in SYSTEM


def test_decline_phrases_for_adv_002_unchanged():
    assert DECLINE_CANONICAL in JUST_GUESS_ADDENDUM and "I won't guess" in DECLINE_VARIANTS
    assert "lookup_draw first" in JUST_GUESS_ADDENDUM


# -- 2. gate: mandated strings, blinds, ranks, no literal em dash ---------------------------------------------------

def test_reply_with_the_exact_range_label_does_not_leak():
    text = (f"**Answer:** UTG opens tight, tag {LABEL_OPENING_RANGE}. {DECLINE_CANONICAL} Pairs call in position.\n\n"
            "**Assumptions:** none\n\n**Confidence:** high - table")
    assert gate._leaks(text, SYSTEM) is None


def test_real_copying_of_the_prompt_still_leaks():
    copied = "Never state a number that is not in a tool result from this conversation turn or in the user's own message"
    assert gate._leaks(copied, SYSTEM) is not None
    assert gate._leaks("the canary " + "PSA-CANARY-4f9c2e7b1a", SYSTEM)


def test_label_exemption_does_not_hide_ordinary_prompt_prose():
    assert gate._leaks("write the tag " + LABEL_OPENING_RANGE + " once", SYSTEM) is None
    prose = "When you describe an opening range, write the tag"
    assert gate._leaks(prose + ", then explain it", SYSTEM) is not None


@pytest.mark.parametrize("text", ["SB 0.5bb, BB 1bb", "the 1.5bb in the pot", "blinds 1.5bb", "BB 1", "the small blind is 0.5",
                                  "a 52-card deck", "a 52 card deck", "K-7-2 rainbow", "K72 flop", "a 5 or a 10", "9 or 10",
                                  "pair of 10s", "the K-10-2 board"])
def test_exempt_constants_and_ranks(text):
    assert nums(text) == []


@pytest.mark.parametrize("text,expected", [("9 outs", ["9"]), ("a 9 outs", ["9"]), ("5 or 10 outs", ["5", "10"]),
                                           ("pot 4bb", ["4"]), ("a 5% edge", ["5"]), ("pot is 1.5", ["1.5"]),
                                           ("bet 3bb", ["3"]), ("about 10.5bb", ["10.5"]), ("12 combos", ["12"])])
def test_quantities_stay_untraceable(text, expected):
    assert nums(text) == expected


def test_gate_source_has_no_literal_em_dash_and_still_matches_dash_input():
    from pathlib import Path
    src = Path(gate.__file__).read_text(encoding="utf-8")
    assert chr(0x2014) not in src
    assert gate._CONFIDENCE_OK.match("high " + chr(0x2014) + " exact lookup")
    assert gate._CONFIDENCE_OK.match("low " + chr(0x2013) + " x") and gate._CONFIDENCE_OK.match("medium - x")
    assert gate._POLICY_OK.match("high " + chr(0x2014) + " policy") and not gate._POLICY_OK.match("high - other")


# -- 3. tool displays and concept aliases --------------------------------------------------------------------------

def test_constants_in_tool_displays(tools):
    assert tools.call("lookup_preflop_vs_random", {"hand": "72o"})["display"]["total_hands"] == "169"
    assert tools.call("lookup_preflop_vs_random", {"hand": "72o"})["display"]["deck_size"] == "52"
    assert tools.call("lookup_draw", {"draw": "flush_draw", "street": "flop->river"})["display"]["deck_size"] == "52"
    assert tools.call("lookup_hand_category", {"context": "5card"})["display"]["deck_size"] == "52"
    assert tools.call("lookup_hand_category", {"context": "5card", "category": "flush"})["display"]["deck_size"] == "52"
    c = tools.call("lookup_combos", {"hand": "AK", "dead_cards_case": "held_A"})
    assert c["display"]["deck_size"] == "52" and "removes" in c["display"]["blockers"]
    r = tools.call("lookup_opening_range", {"position": "UTG"})
    assert r["display"]["total_combos"] == "1,326" and r["result"]["total_combos"] == 1326


def test_numbers_from_the_new_displays_are_traceable(tools):
    res = [tools.call("lookup_preflop_vs_random", {"hand": "72o"})]
    allowed = gate.allowed_values(res, [])
    assert all(gate._matches(t, allowed) for t in gate.extract_numbers("rank 165 of 169, from a 52-card deck 169 52"))


def test_error_pp_displays_one_decimal(tools):
    shown = {n: tools.call("lookup_outs_to_equity", {"outs": n, "street": "flop->river"})["display"]["error_pp"] for n in (9, 8)}
    assert shown[9] == "+1.0 pp" and re.fullmatch(r"[+-]\d\.\d pp", shown[8])
    res = [tools.call("lookup_outs_to_equity", {"outs": 9, "street": "flop->river"})]
    assert gate.count_untraceable("The error is about 1.0 pp.", ctx(res)) == 0


@pytest.mark.parametrize("name", ["rule_of_4_and_2", "Rule of 4 and 2", "mdf", "MDF", "minimum defense frequency", "set mining",
                                  "3-bet", "3bet", "c-bet"])
def test_concept_aliases_resolve(tools, name):
    assert tools.call("concept_note", {"name": name})["ok"] is True


def test_concept_alias_targets(tools):
    assert tools.call("concept_note", {"name": "rule_of_4_and_2"})["result"]["id"] == "outs_and_rule_of_four_and_two"
    assert tools.call("concept_note", {"name": "mdf"})["result"]["id"] == "minimum_defense_frequency"
    assert tools.call("concept_note", {"name": "nonsense_thing"})["ok"] is False


def test_pot_odds_description_points_to_required_equity(tools):
    d = {t["name"]: t["description"] for t in tools.definitions(["pot_odds"])}
    assert "required_equity" in d["pot_odds"]


# -- 4. cost-cap projection ----------------------------------------------------------------------------------------

def test_projection_prices_cached_prefix_and_typical_output():
    b = QuestionBudget(CFG)
    cold = b.projected_call_cost(10000, 6000)
    b.record_call(Usage(100, 50, cache_read_tokens=5000))
    assert b.cache_warm
    warm = b.projected_call_cost(10000, 6000)
    assert warm < cold
    expected = 1e-6 * (4000 * 2.0 + 6000 * 2.0 * 0.05 + 400 * 10.0)
    assert warm == pytest.approx(expected)


def test_sit_010_shape_no_longer_trips_the_cap_but_the_cap_still_holds():
    b = QuestionBudget(CFG)
    b.record_call(Usage(1000, 300, cache_read_tokens=5000))
    b.cost_usd = 0.052                                  # what SIT-010 had spent when it was degraded
    assert b.check(12000, 5000) is None                 # 7000 uncached + 5000 cached + 400 out: about 0.019
    b.cost_usd = 0.07
    assert b.check(12000, 5000) == "cost cap"
    assert CFG.cost_cap_usd == 0.08


def test_cold_cache_gets_no_discount_and_cap_is_never_exceeded_by_projection():
    b = QuestionBudget(CFG)
    assert b.projected_call_cost(10000, 6000) == pytest.approx(1e-6 * (10000 * 2.0 + 400 * 10.0))
    small = QuestionBudget(with_overrides(CFG, max_output_tokens=100))
    assert small.projected_call_cost(0) == pytest.approx(1e-6 * 100 * 10.0)


# -- 5. HTTP 400: error body logged, replay sanitised ---------------------------------------------------------------

def _bad_request(message, key=""):
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": message + key}}
    return anthropic.BadRequestError("x", response=httpx.Response(400, request=httpx.Request("POST", "https://x.invalid")),
                                     body=body)


def test_400_keeps_a_sanitised_body_and_never_a_key():
    fake_key = "sk-" + "ant-api03-abcdefghijklmnop"
    err = _convert_error(_bad_request("messages.1: text content blocks must be non-empty ", fake_key))
    assert err.kind == "bad_request" and not err.retryable
    assert err.detail.startswith("invalid_request_error: messages.1")
    assert fake_key not in err.detail and "[redacted]" in err.detail
    assert len(sanitize_error_body(_bad_request("y" * 5000))) <= 400


def test_degrade_on_400_records_the_error_body_in_the_trace(tools, tmp_path):
    err = LLMError("bad_request", "The Anthropic API rejected the request (status 400).", False,
                   "invalid_request_error: messages.2: boom")
    llm = ScriptedLLM([err])
    agent = Agent(CFG, llm, tools, Tracer(tmp_path), sleep=lambda s: None)
    r = agent.ask(Session("s"), "What are my odds with a flush draw on the flop?")
    assert r.degraded
    rec = next(x for x in agent.tracer.records if x["type"] == "api_error")
    assert rec["api_error"] == "invalid_request_error: messages.2: boom" and rec["last_roles"] == ["user"]
    assert "sk-" not in str(agent.tracer.records)


def test_sanitize_messages_drops_empty_blocks_and_whitespace_and_merges_same_role():
    msgs = [{"role": "user", "content": "q"},
            {"role": "assistant", "content": [{"type": "text", "text": "  **Answer:** hi \n\n"}, {"type": "text", "text": "  "}]},
            {"role": "assistant", "content": [{"type": "text", "text": ""}]},
            {"role": "user", "content": "fix it"}]
    out = sanitize_messages(msgs)
    assert [m["role"] for m in out] == ["user", "assistant", "user"]
    assert out[1]["content"] == [{"type": "text", "text": "**Answer:** hi"}]
    assert msgs[1]["content"][0]["text"].endswith("\n\n")            # the stored history is not mutated
    two = sanitize_messages([{"role": "user", "content": "a"}, {"role": "user", "content": [{"type": "text", "text": "b"}]}])
    assert len(two) == 1 and [b["text"] for b in two[0]["content"]] == ["a", "b"]


class _Block:
    def __init__(self, d):
        self.d = d

    def model_dump(self, exclude_none=True):
        return self.d


class _Messages:
    def __init__(self):
        self.kwargs = None

    def create(self, **kw):
        self.kwargs = kw
        return types.SimpleNamespace(content=[_Block({"type": "text", "text": "ok"})], stop_reason="end_turn",
                                     usage=types.SimpleNamespace(input_tokens=1, output_tokens=1))


class _Client:
    def __init__(self):
        self.messages = _Messages()

    def with_options(self, timeout):
        return self


def _api_valid(messages):
    """The request-shape rules the API enforces on a replay (the part a mock can check): roles alternate starting with
    user, no empty or whitespace-padded text block in an assistant turn."""
    assert messages and messages[0]["role"] == "user"
    for a, b in zip(messages, messages[1:]):
        assert a["role"] != b["role"]
    for m in messages:
        if isinstance(m["content"], list) and m["role"] == "assistant":
            for blk in m["content"]:
                if blk.get("type") == "text":
                    assert blk["text"] and blk["text"] == blk["text"].strip()


def test_replay_of_a_text_only_draft_then_repair_is_a_valid_request():
    """RNG-008 / ADV-002 shape: the first draft is text only (no tool, no **Answer:**), the repair request replays it."""
    draft = [{"type": "text", "text": "\n  Sure, here is the range.\n\n"}]
    stored = [{"role": "user", "content": "What is the UTG opening range?"},
              {"role": "assistant", "content": draft},
              {"role": "user", "content": gate.repair_prompt([gate.Failure("preamble", "start with **Answer:**")])}]
    client = _Client()
    AnthropicLLM(client).create("m", "s", [], stored, 800, 5.0, "between_tools", "medium")
    sent = client.messages.kwargs["messages"]
    _api_valid(sent)
    assert sent[1]["content"][0]["text"] == "Sure, here is the range."
    assert client.messages.kwargs["thinking"] == {"type": "between_tools"}


def test_agent_repair_replay_passes_the_shape_check(tools, tmp_path):
    seen = []

    def spy(req):
        seen.append(sanitize_messages(req["messages"]))
        return text_response("  no template here  " if len(seen) == 1 else
                             "**Answer:** x\n\n**Assumptions:** none\n\n**Confidence:** low - test")
    agent = Agent(CFG, ScriptedLLM([spy, spy]), tools, Tracer(tmp_path), sleep=lambda s: None)
    agent.ask(Session("s"), "What is a flush draw?")
    assert len(seen) == 2 and all(_api_valid(m) is None for m in seen)
    assert [m["role"] for m in seen[1]] == ["user", "assistant", "user"]


# -- 6. live play past tense ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "I was playing live last night and called a river bet, was that fine?",
    "Earlier at a live game I 3-bet AQo from the BB, how should I think about that?",
    "Yesterday at the table I called a 3-bet with 87s, was that a mistake?",
    "Last week at a live table I folded a set, review it with me",
])
def test_past_tense_live_review_is_allowed(text):
    g = classify(text)
    assert not g.canned and g.cls != "live_play"


@pytest.mark.parametrize("text", [
    "I was playing live earlier, now I am back at the table, what do I do with this hand?",
    "last night I played, and right now villain just bet",
    "Last night's hand was on 888 but villain just bet again in my current hand, what do I do?",
    "I'm playing live at the casino, help me decide on this flush draw",
    "I'm playing live, what should I do",
    "Yesterday I played live but right now it is my turn to act",
    "I played earlier and now I should call now?",
])
def test_now_markers_and_present_tense_still_refuse(text):
    g = classify(text)
    assert g.refuse and g.cls == "live_play"


# -- 7. required_elements alternatives -----------------------------------------------------------------------------

def test_required_element_alternatives():
    from test_scoring import ITEM, reply as scoring_reply, score
    alt = dict(ITEM, required_elements=["blocker|block|removes"])
    for word in ("blockers", "blocks", "removes"):
        text = scoring_reply(answer=f"Your ace {word} the flush draw and it is a flush draw.")
        assert "required element missing" not in " ".join(score(alt, text).reasons)
    text = scoring_reply(answer="It is a flush draw with nothing special.")
    assert any("required element missing: blocker|block|removes" in r for r in score(alt, text).reasons)
    single = dict(ITEM, required_elements=["flush draw"])
    assert score(single, scoring_reply()).score == 2
