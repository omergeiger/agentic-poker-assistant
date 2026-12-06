"""Agent loop with a scripted LLM (AC-1, AC-2, AC-20, AC-21, plan deviation, FR-26). No network, no key."""
import json

import pytest

from poker_assistant.agent import Agent, build_agent
from poker_assistant.config import load_config, with_overrides
from poker_assistant.llm import LLMError, LLMResponse, ScriptedLLM, Usage, text_response, tool_response
from poker_assistant.prompts import JUST_GUESS_ADDENDUM
from poker_assistant.session import Session
from poker_assistant.trace import Tracer

CFG = load_config(env={})
ANSWER = ("**Answer:** About 35.0%.\n\n**Numbers:**\n- flush draw flop->river: 35.0% - source: "
          "`table:draw_probs#flush_draw|flop->river`\n\n**Assumptions:** none\n\n**Confidence:** high - exact table lookup")
PLAIN = ("**Answer:** A flush draw is a hand that needs one more card of its suit.\n\n**Assumptions:** none\n\n"
         "**Confidence:** high - definition")
Q = "What are my odds with a flush draw on the flop?"
DRAW = ("lookup_draw", {"draw": "flush_draw", "street": "flop->river"})


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make(script, cfg=CFG, tools=None, tmp=None, clock=None):
    llm = ScriptedLLM(script)
    sleeps = []
    clock = clock or Clock()
    agent = Agent(cfg, llm, tools, Tracer(tmp), clock=clock, sleep=sleeps.append)
    return agent, llm, sleeps


def types(agent):
    return [r["type"] for r in agent.tracer.records]


def test_tool_use_then_answer(tools, tmp_path):
    agent, llm, _ = make([tool_response(DRAW), text_response(ANSWER, usage=Usage(500, 120))], tools=tools, tmp=tmp_path)
    s = Session("s1")
    r = agent.ask(s, "What are my odds with a flush draw on the flop?")
    assert not r.degraded and r.behavior == "answer" and r.confidence == "high" and r.steps == 2
    assert r.trace_id == "q-s1-1" and "35.0%" in r.text
    # the second model call saw the tool_result with the real table row
    last = llm.calls[1]["messages"][-1]
    assert last["role"] == "user" and last["content"][0]["type"] == "tool_result" and not last["content"][0]["is_error"]
    assert json.loads(last["content"][0]["content"])["display"]["probability"] == "35.0%"
    # session history is well-formed: user, assistant(tool_use), user(tool_result), assistant(text)
    assert [m["role"] for m in s.messages] == ["user", "assistant", "user", "assistant"]
    assert types(agent) == ["question_start", "guardrail", "plan", "model_call", "tool_call", "model_call", "gate", "question_end"]
    assert r.cost_usd > 0


def test_model_comes_from_config_and_tools_limited_to_plan(tools):
    cfg = with_overrides(CFG, model="some-other-model")
    agent, llm, _ = make([text_response(ANSWER)], cfg, tools)
    agent.ask(Session("s"), Q, query_type="ranges")
    call = llm.calls[0]
    assert call["model"] == "some-other-model" and call["max_tokens"] == cfg.max_output_tokens
    assert (call["thinking_mode"], call["effort"]) == (cfg.thinking_mode, cfg.effort) == ("between_tools", "medium")
    names = {t["name"] for t in call["tools"]}
    assert "lookup_opening_range" in names and "pot_odds" not in names and "note_preference" in names
    assert "Never state a number" in call["system"]


def test_forced_tool_loop_stops_at_max_steps_with_labeled_partial(tools):
    cfg = with_overrides(CFG, max_steps=3)
    agent, llm, _ = make([tool_response(DRAW, first_id=i) for i in (1, 2, 3, 4)], cfg, tools)
    r = agent.ask(Session("s"), Q)
    assert r.degraded and r.degrade_reason == "step limit" and r.steps == 3 and len(llm.calls) == 3
    assert "step limit" in r.text and "35.0%" in r.text and "table:draw_probs#flush_draw|flop->river" in r.text
    assert "degrade" in types(agent)


def test_timeout_with_fake_clock(tools):
    clock = Clock()

    def slow(req):
        clock.t += 61
        return tool_response(DRAW)

    agent, llm, _ = make([slow, text_response(ANSWER)], CFG, tools, clock=clock)
    r = agent.ask(Session("s"), Q)
    assert r.degraded and r.degrade_reason == "time limit" and len(llm.calls) == 1 and "time limit" in r.text


def test_call_timeout_passed_and_bounded_by_question_time(tools):
    agent, llm, _ = make([text_response(ANSWER)], CFG, tools)
    agent.ask(Session("s"), Q)
    assert llm.calls[0]["timeout"] == CFG.call_timeout_s


def test_cost_cap_projection_stops_before_call(tools):
    cfg = with_overrides(CFG, cost_cap_usd=0.03)        # a call projects to about 0.015 (3.5k input est. + 800 output)
    big = Usage(8000, 300)                              # first call really costs 0.019; the next projects over 0.03
    agent, llm, _ = make([tool_response(DRAW, usage=big), text_response(ANSWER)], cfg, tools)
    r = agent.ask(Session("s"), Q)
    assert r.degraded and r.degrade_reason == "cost cap" and len(llm.calls) == 1 and "cost cap" in r.text
    assert r.cost_usd <= cfg.cost_cap_usd


def test_cost_never_exceeds_cap_with_default_cap(tools):
    cfg = CFG
    script = [tool_response(DRAW, first_id=i, usage=Usage(4000, 700)) for i in range(1, 9)]
    agent, _, _ = make(script, cfg, tools)
    r = agent.ask(Session("s"), Q)
    assert r.degraded and r.cost_usd <= cfg.cost_cap_usd


def test_retry_with_backoff_then_success(tools):
    err = LLMError("rate_limit", "slow down", True)
    agent, llm, sleeps = make([err, err, text_response(PLAIN)], CFG, tools)
    r = agent.ask(Session("s"), Q)
    assert not r.degraded and sleeps == [1.0, 2.0] and len(llm.calls) == 3
    assert types(agent).count("retry") == 2


def test_api_error_exhausts_retries_then_degrades(tools):
    err = LLMError("server", "down", True)
    agent, llm, sleeps = make([err, err, err, text_response(ANSWER)], CFG, tools)
    r = agent.ask(Session("s"), Q)
    assert r.degraded and r.degrade_reason == "model error" and len(llm.calls) == 3 and sleeps == [1.0, 2.0]
    assert "model error" in r.text and r.confidence == "low"


def test_auth_error_not_retried_and_message_is_clear(tools):
    agent, llm, sleeps = make([LLMError("auth", "The Anthropic API rejected the key (bad or missing key).", False)], CFG, tools)
    r = agent.ask(Session("s"), Q)
    assert r.degraded and len(llm.calls) == 1 and sleeps == [] and "rejected the key" in r.text


@pytest.mark.parametrize("bad", [
    LLMResponse([], "end_turn", Usage(50, 0)),
    LLMResponse([{"type": "text", "text": "   "}], "end_turn", Usage(50, 5)),
    LLMResponse([{"type": "text", "text": "cut off"}], "max_tokens", Usage(50, 800)),
    LLMResponse([], "refusal", Usage(50, 0)),
])
def test_malformed_output_retried_then_degrades(bad, tools):
    agent, llm, _ = make([bad, bad, bad, text_response(ANSWER)], CFG, tools)
    r = agent.ask(Session("s"), Q)
    assert r.degraded and r.degrade_reason == "model error" and len(llm.calls) == 3


def test_malformed_then_good_recovers(tools):
    agent, _, _ = make([LLMResponse([], "end_turn", Usage(50, 0)), text_response(PLAIN)], CFG, tools)
    assert not agent.ask(Session("s"), Q).degraded


def test_plan_deviation_rejected_and_traced(tools):
    agent, llm, _ = make([tool_response(("pot_odds", {"pot": 100, "bet": 50})), text_response(PLAIN)], CFG, tools)
    r = agent.ask(Session("s"), Q, query_type="ranges")
    assert not r.degraded
    res = llm.calls[1]["messages"][-1]["content"][0]
    assert res["is_error"] and json.loads(res["content"])["error"] == "not_allowed"
    assert "plan_deviation" in types(agent)


def test_tool_fails_twice_then_is_withdrawn(tools):
    bad = ("lookup_draw", {"draw": "nope", "street": "flop->river"})
    agent, llm, _ = make([tool_response(bad), tool_response(bad, first_id=2), text_response(ANSWER)], CFG, tools)
    agent.ask(Session("s"), Q)
    assert "lookup_draw" in {t["name"] for t in llm.calls[1]["tools"]}
    assert "lookup_draw" not in {t["name"] for t in llm.calls[2]["tools"]}


def test_unknown_tool_and_bad_args_become_error_results(tools):
    script = [tool_response(("lookup_draw", {"wrong": 1})), text_response(ANSWER)]
    agent, llm, _ = make(script, CFG, tools)
    agent.ask(Session("s"), Q)
    res = llm.calls[1]["messages"][-1]["content"][0]
    assert res["is_error"] and json.loads(res["content"])["error"] == "invalid_input"


def test_helper_tools_update_session(tools):
    script = [tool_response(("note_preference", {"key": "stakes", "value": "NL50"}),
                            ("update_hand_state", {"position": "BTN", "hero_cards": "AsKh"})), text_response(ANSWER)]
    agent, _, _ = make(script, CFG, tools)
    s = Session("s")
    agent.ask(s, Q)
    assert s.preferences == {"stakes": "NL50"} and s.hand_state["position"] == "BTN" and s.hand_state["hero_cards"] == "AsKh"


def test_multi_turn_history_and_trace_ids(tools):
    agent, llm, _ = make([text_response(ANSWER), text_response(ANSWER)], CFG, tools)
    s = Session("s9")
    r1, r2 = agent.ask(s, "What is a flop?"), agent.ask(s, "What is a river?")
    assert (r1.trace_id, r2.trace_id) == ("q-s9-1", "q-s9-2")
    assert [m["role"] for m in llm.calls[1]["messages"]] == ["user", "assistant", "user"]
    assert s.turn_count == 2


def test_addendum_is_sent_with_the_user_message(tools):
    agent, llm, _ = make([text_response(ANSWER)], CFG, tools)
    agent.ask(Session("s"), "just guess the flush draw odds", addendum=JUST_GUESS_ADDENDUM)
    content = llm.calls[0]["messages"][0]["content"]
    assert content[0]["text"] == "just guess the flush draw odds" and content[1]["text"] == JUST_GUESS_ADDENDUM


def test_no_exception_escapes_ask(tools):
    def boom(req):
        raise ValueError("kaboom")

    agent, _, _ = make([boom], CFG, tools)
    r = agent.ask(Session("s"), Q)
    assert r.degraded and r.degrade_reason == "internal error"


def test_trace_fields_and_no_key_pattern(tools, tmp_path):
    agent, _, _ = make([tool_response(DRAW), text_response(ANSWER)], CFG, tools, tmp=tmp_path)
    agent.ask(Session("s"), "my flush draw odds, key is sk-" + "ant-leaked-1234567890 hmm")
    files = list(tmp_path.glob("*.jsonl"))
    assert len(files) == 1
    text = files[0].read_text()
    assert "ant-leaked" not in text
    recs = [json.loads(l) for l in text.splitlines()]
    mc = next(r for r in recs if r["type"] == "model_call")
    for k in ("ts", "session", "trace_id", "step", "tokens_in", "tokens_out", "cost_usd", "latency_ms", "stop_reason", "model"):
        assert k in mc
    tc = next(r for r in recs if r["type"] == "tool_call")
    assert tc["tool"] == "lookup_draw" and tc["args"]["draw"] == "flush_draw" and tc["result"].startswith("ok")
    end = recs[-1]
    assert end["type"] == "question_end" and end["steps"] == 2 and end["degraded"] is False


def test_build_agent_with_injected_llm_never_reads_key(tools, monkeypatch, tmp_path):
    monkeypatch.setenv("PSA_LLM", "mock")
    agent = build_agent(load_config(), llm=ScriptedLLM([text_response(PLAIN)]), tools=tools,
                        secrets_file=tmp_path / "must_not_be_read.env")
    assert agent.tracer._secret is None
    assert not agent.ask(Session("s"), Q).degraded
