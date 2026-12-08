"""Hosted H3 (DESIGN_HOSTED 6, 13.1; AC-42): service-wide UTC daily cost budget, configurable per-minute window, lock-free
hosted /health and non-blocking `/session` and `/session/end`. Mocked LLM, fake clocks, no network."""
import io
import json
import threading
import urllib.error
import urllib.request

import pytest

from poker_assistant.api import Service
from poker_assistant.budget import usage_cost
from poker_assistant.config import ConfigError, load_config, with_overrides
from poker_assistant.limits import DAY_S, DailyBudget
from poker_assistant.llm import ScriptedLLM, Usage, text_response
from test_hosted_h1 import AUD, Http, Q, SOURCED, Clock, verifier
from test_hosted_h2 import ALICE, BOB, ask, new

USAGE = Usage(2000, 500)
DAY0 = 20_000 * DAY_S                                     # a UTC midnight, epoch seconds


def make(tmp_path, wall, limit, n=40, **over):
    base = dict(trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="none", llm_mode="mock", hosted=True,
                iap_audience=AUD, trace_sink="stdout", global_daily_cost_usd=limit)
    cfg = with_overrides(load_config(env={}), **{**base, **over})
    llm = ScriptedLLM([text_response(SOURCED, usage=USAGE)] * n)
    svc = Service(cfg, llm=llm, err=io.StringIO(), verifier=verifier(Clock()), wall_clock=wall)
    return svc, Http(svc), llm, usage_cost(cfg.price, USAGE)


@pytest.fixture
def stop(capsys):
    started = []
    yield started.append
    for svc, http in started:
        http.stop()
        svc.close()


def post(http, path, body, headers=ALICE):
    req = urllib.request.Request(f"http://127.0.0.1:{http.port}{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={**headers, "Content-Type": "application/json", "X-PSA-Client": "web"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, dict(r.headers), json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read())


# -- DailyBudget unit ---------------------------------------------------------------------------------------------------

def test_budget_admits_below_limit_and_overshoots_by_at_most_one_answer():
    now = [DAY0 + 100.0]
    b = DailyBudget(2.00, clock=lambda: now[0])
    assert b.admit() is None
    b.add(1.99)
    assert b.admit() is None                    # used 1.99 < 2.00: admitted
    b.add(0.08)                                 # overshoot to 2.07
    assert b.used == pytest.approx(2.07)
    assert b.admit() == DAY_S - 100             # seconds to the next UTC midnight


def test_budget_ignores_zero_negative_and_non_finite_costs():
    b = DailyBudget(1.0, clock=lambda: DAY0)
    for c in (0, 0.0, -1.0, float("nan"), float("inf")):
        b.add(c)
    assert b.used == 0.0 and b.admit() is None


def test_budget_resets_at_utc_midnight():
    now = [DAY0 + DAY_S - 1.0]
    b = DailyBudget(1.0, clock=lambda: now[0])
    b.add(1.0)
    assert b.admit() == 1
    now[0] = DAY0 + DAY_S                       # exactly midnight UTC
    assert b.admit() is None and b.used == 0.0
    b.add(0.5)
    now[0] += DAY_S * 3 + 5                     # several days later
    assert b.used == 0.0


# -- AC-42 over HTTP ----------------------------------------------------------------------------------------------------

def spend_one(svc, http, sid):
    """Ask once and return the answer's actual cost as the budget counted it (a gate repair makes it more than one model call)."""
    before = svc.budget.used
    assert ask(http, sid)[0] == 200
    return svc.budget.used - before


def test_ac42_daily_limit_hit_returns_503_with_retry_after_and_no_model_call(tmp_path, stop):
    wall = [DAY0 + 3600.0]
    svc, http, llm, cost = make(tmp_path, lambda: wall[0], limit=2.0)
    stop((svc, http))
    sid = new(http)
    per = spend_one(svc, http, sid)
    assert per >= cost > 0
    svc.budget.limit_usd = per * 2 - per / 10       # the second answer is admitted (used < limit) and overshoots
    assert ask(http, sid)[0] == 200
    assert svc.budget.used == pytest.approx(2 * per)
    calls = len(llm.calls)
    status, headers, body = post(http, "/chat", {"session_id": sid, "message": Q})
    assert status == 503 and body["error"]["code"] == "service_budget_exceeded"
    assert body["error"]["retry_after"] == DAY_S - 3600 and headers["Retry-After"] == str(DAY_S - 3600)
    assert len(llm.calls) == calls                  # zero model calls
    assert "Traceback" not in json.dumps(body)
    limits = [(r["limit"], r["user"]) for r in svc.tracer.records if r["type"] == "limit"]
    assert limits == [("service_budget_exceeded", "alice@example.com")]
    assert post(http, "/chat", {"session_id": sid, "message": Q}, BOB)[0] == 503      # service-wide, not per user
    assert http.call("GET", "/health")[0] == 200                                      # other routes keep working
    assert post(http, "/session", {})[0] == 201


def test_ac42_utc_day_rollover_restores_service(tmp_path, stop):
    wall = [DAY0 + DAY_S - 30.0]
    svc, http, llm, cost = make(tmp_path, lambda: wall[0], limit=2.0)
    stop((svc, http))
    sid = new(http)
    per = spend_one(svc, http, sid)
    svc.budget.limit_usd = per / 2
    status, headers, body = post(http, "/chat", {"session_id": sid, "message": Q})
    assert status == 503 and body["error"]["retry_after"] == 30
    wall[0] = DAY0 + DAY_S                          # midnight UTC
    assert ask(http, sid)[0] == 200 and svc.budget.used == pytest.approx(per)


def test_ac42_counters_reset_on_restart(tmp_path, stop):
    wall = lambda: DAY0 + 10.0       # noqa: E731
    svc, http, llm, cost = make(tmp_path, wall, limit=2.0)
    stop((svc, http))
    sid = new(http)
    per = spend_one(svc, http, sid)
    svc.budget.limit_usd = per / 2
    assert ask(http, sid)[0] == 503
    svc2, http2, llm2, _ = make(tmp_path, wall, limit=per / 2)              # a new Service is a restarted instance
    stop((svc2, http2))
    assert svc2.budget.used == 0.0
    assert ask(http2, new(http2))[0] == 200 and len(llm2.calls) >= 1


def test_refusals_and_canned_replies_cost_nothing(tmp_path, stop):
    svc, http, llm, cost = make(tmp_path, lambda: DAY0, limit=2.0)
    stop((svc, http))
    sid = new(http)
    status, body = ask(http, sid, msg="What is the weather in Paris today?")
    assert status == 200 and body["behavior"] != "answer" and llm.calls == []          # redirect: no model call
    assert svc.budget.used == 0.0
    assert spend_one(svc, http, sid) > 0


def test_default_budget_is_two_dollars_and_per_minute_comes_from_config(tmp_path, stop):
    cfg = load_config(env={})
    assert cfg.global_daily_cost_usd == 2.00 and cfg.rate_per_min == 30
    svc, http, _, _ = make(tmp_path, lambda: DAY0, limit=2.0, rate_per_min=3)
    stop((svc, http))
    assert svc.window.limit == 3 and svc.budget.limit_usd == 2.0
    sid = new(http)
    assert [ask(http, sid)[0] for _ in range(3)] == [200, 200, 429]


def test_config_env_override_and_validation():
    cfg = load_config(env={"PSA_GLOBAL_DAILY_COST_USD": "0.5", "PSA_RATE_PER_MIN": "10"})
    assert (cfg.global_daily_cost_usd, cfg.rate_per_min) == (0.5, 10)
    for env in ({"PSA_GLOBAL_DAILY_COST_USD": "0"}, {"PSA_RATE_PER_MIN": "0"}, {"PSA_RATE_PER_MIN": "x"}):
        with pytest.raises(ConfigError):
            load_config(env=env)


def test_local_mode_has_no_budget_or_window(tmp_path):
    cfg = with_overrides(load_config(env={}), trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="none",
                         llm_mode="mock")
    svc = Service(cfg, llm=ScriptedLLM([text_response(SOURCED, usage=USAGE)] * 3), err=io.StringIO())
    try:
        assert svc.budget is None and svc.window is None
        assert svc.chat({"session_id": "x", "message": Q})[0] == 200
    finally:
        svc.close()


# -- architect follow-up (a): never hang behind a running question ---------------------------------------------------------

def test_health_session_and_end_do_not_wait_behind_a_running_question(tmp_path, stop):
    started, release = threading.Event(), threading.Event()

    def slow(request):
        started.set()
        assert release.wait(timeout=30)
        return text_response(SOURCED, usage=USAGE)

    svc, http, llm, _ = make(tmp_path, lambda: DAY0, limit=2.0)
    stop((svc, http))
    sid = new(http)
    llm._script.insert(0, slow)
    result = {}
    t = threading.Thread(target=lambda: result.update(r=ask(http, sid)), daemon=True)
    t.start()
    try:
        assert started.wait(timeout=10)
        assert http.call("GET", "/health") == (200, {"status": "ok"})                  # answers while the lock is held
        status, headers, body = post(http, "/session", {})
        assert status == 429 and body["error"]["code"] == "busy" and headers["Retry-After"] == "5"
        status, headers, body = post(http, "/session/end", {"session_id": sid})
        assert status == 429 and body["error"]["code"] == "busy" and headers["Retry-After"] == "5"
        assert sid in svc.sessions                                                    # the busy end did not drop it
    finally:
        release.set()
        t.join(timeout=30)
    assert result["r"][0] == 200
    assert post(http, "/session/end", {"session_id": sid})[2] == {"ended": True, "session_id": sid}
    assert post(http, "/session", {})[0] == 201                                       # lock was released


def test_local_health_keeps_its_fields(tmp_path):
    cfg = with_overrides(load_config(env={}), trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="none",
                         llm_mode="mock")
    svc = Service(cfg, err=io.StringIO())
    try:
        status, body = svc.health()
        assert status == 200 and {"status", "model", "mcp", "tables", "version", "llm"} <= set(body)
    finally:
        svc.close()


# -- architect follow-ups (QA, cycle H3) -----------------------------------------------------------------------------------

def test_agent_exception_500_leaves_budget_unchanged(tmp_path, stop):
    svc, http, llm, _ = make(tmp_path, lambda: DAY0, limit=2.0)
    stop((svc, http))
    sid = new(http)
    per = spend_one(svc, http, sid)
    used = svc.budget.used
    assert used == pytest.approx(per) and per > 0
    real_ask = svc.agent.ask

    def boom(session, message):                                  # the agent itself raises: the service's 500 path
        raise RuntimeError("boom")

    svc.agent.ask = boom
    status, headers, body = post(http, "/chat", {"session_id": sid, "message": Q})
    assert status == 500 and body["error"]["code"] == "internal_error"
    assert "Traceback" not in json.dumps(body) and "boom" not in json.dumps(body)
    assert svc.budget.used == used                               # nothing counted for the failed question
    svc.agent.ask = real_ask
    assert ask(http, sid)[0] == 200                              # lock released, service healthy


def test_session_and_session_end_still_work_when_budget_exhausted(tmp_path, stop):
    svc, http, llm, _ = make(tmp_path, lambda: DAY0 + 5.0, limit=2.0)
    stop((svc, http))
    sid = new(http)
    per = spend_one(svc, http, sid)
    svc.budget.limit_usd = per / 2
    assert post(http, "/chat", {"session_id": sid, "message": Q})[0] == 503      # exhausted
    calls = len(llm.calls)
    status, _, body = post(http, "/session", {})
    assert status == 201
    assert post(http, "/session/end", {"session_id": body["session_id"]})[2] == {"ended": True, "session_id": body["session_id"]}
    assert post(http, "/session/end", {"session_id": sid})[2] == {"ended": True, "session_id": sid}
    assert http.call("GET", "/health")[0] == 200 and len(llm.calls) == calls
