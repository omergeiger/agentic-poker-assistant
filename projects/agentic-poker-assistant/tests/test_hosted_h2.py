"""Hosted H2 (DESIGN_HOSTED 5, 6, 7.1, 13.1): server-issued sessions bound to the verified email, 404 rules, the per-minute
window and one-at-a-time rule, `user` on every trace record, and the architect follow-ups 1 to 4. Mocked LLM, no network."""
import io
import json
import re
import threading

import pytest

from poker_assistant.api import HOSTED_NOTICE, MAX_SESSIONS, Service
from poker_assistant.config import ConfigError, load_config, with_overrides
from poker_assistant.jwt_verify import JwtError
from poker_assistant.llm import ScriptedLLM, text_response
from test_hosted_h1 import (AUD, KEY, NOW, Fetcher, Http, Q, SOURCED, Clock, b64, jwk, token, verifier)

ALICE = {"x-goog-iap-jwt-assertion": token()}
BOB = {"x-goog-iap-jwt-assertion": token(email="Bob@Example.com")}
NOT_FOUND = (404, {"error": {"code": "session_not_found", "message": "no such session; start one with POST /session"}})


def make(tmp_path, llm=None, svc_clock=None, **over):
    base = dict(trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="none", llm_mode="mock", hosted=True,
                iap_audience=AUD, trace_sink="stdout")
    cfg = with_overrides(load_config(env={}), **{**base, **over})
    llm = llm or ScriptedLLM([text_response(SOURCED)] * 80)
    kw = {"clock": svc_clock} if svc_clock else {}
    svc = Service(cfg, llm=llm, err=io.StringIO(), verifier=verifier(Clock()), **kw)
    return svc, Http(svc), llm


@pytest.fixture
def env(tmp_path, capsys):
    svc, http, llm = make(tmp_path)
    yield svc, http, llm
    http.stop()
    svc.close()


def new(http, headers=ALICE):
    status, body = http.call("POST", "/session", headers=headers)
    assert status == 201, body
    return body["session_id"]


def ask(http, sid, headers=ALICE, msg=Q):
    return http.call("POST", "/chat", {"session_id": sid, "message": msg}, headers)


# -- POST /session ------------------------------------------------------------------------------------------------------

def test_post_session_issues_unguessable_ids_bound_to_the_verified_email(env):
    svc, http, _ = env
    a, b = new(http), new(http)
    assert a != b and re.fullmatch(r"[A-Za-z0-9_-]{22}", a)            # token_urlsafe(16): 128 bits
    assert svc.sessions[a].owner == "alice@example.com"
    assert new(http, BOB) and {s.owner for s in svc.sessions.values()} == {"alice@example.com", "bob@example.com"}


def test_notice_is_a_separate_field_with_the_exact_text(env):
    svc, http, _ = env
    status, body = http.call("POST", "/session", headers=ALICE)
    assert status == 201 and set(body) == {"session_id", "notice"}
    assert body["notice"] == HOSTED_NOTICE
    assert HOSTED_NOTICE.startswith("Notice: your questions and the assistant's answers, together with your Google account email")
    assert HOSTED_NOTICE.endswith("The assistant does not remember you between sessions.")
    assert "\n" not in HOSTED_NOTICE
    reply = ask(http, body["session_id"])[1]
    assert "Notice:" not in json.dumps(reply) and "remember you" not in reply["reply"]      # never in answer text


def test_post_session_needs_identity_and_the_csrf_header(env):
    svc, http, llm = env
    assert http.call("POST", "/session", json_ct=False, client=False)[0] == 400        # no CSRF header, before identity
    assert http.call("POST", "/session", headers={"x-goog-iap-jwt-assertion": "junk"})[0] == 401
    assert http.call("POST", "/session", headers=ALICE, client=False)[0] == 400
    assert svc.sessions == {} and llm.calls == []
    assert http.call("GET", "/session", headers=ALICE)[0] == 405


# -- ownership ----------------------------------------------------------------------------------------------------------

def test_client_chosen_id_is_rejected_and_creates_nothing(env):
    svc, http, llm = env
    assert ask(http, "my-own-id") == NOT_FOUND
    assert svc.sessions == {} and llm.calls == []


def test_foreign_id_gets_the_same_404_as_a_nonexistent_id(env):
    svc, http, llm = env
    sid = new(http)
    assert ask(http, sid)[0] == 200
    calls = len(llm.calls)
    foreign, missing = ask(http, sid, BOB), ask(http, "x" * 22, BOB)
    assert foreign == missing == NOT_FOUND
    assert http.call("POST", "/session/end", {"session_id": sid}, BOB) == NOT_FOUND
    assert http.call("POST", "/session/end", {"session_id": "nope"}, BOB) == NOT_FOUND
    assert len(llm.calls) == calls and ask(http, sid)[0] == 200                      # A's session untouched and still works


def test_email_case_maps_to_one_user(env):
    _, http, _ = env
    sid = new(http, {"x-goog-iap-jwt-assertion": token(email="ALICE@example.COM")})
    assert ask(http, sid, ALICE)[0] == 200


def test_session_end_own_then_gone(env):
    svc, http, _ = env
    sid = new(http)
    assert http.call("POST", "/session/end", {"session_id": sid}, ALICE) == (200, {"ended": True, "session_id": sid})
    assert sid not in svc.sessions
    assert ask(http, sid) == NOT_FOUND and http.call("POST", "/session/end", {"session_id": sid}, ALICE) == NOT_FOUND


def test_expired_session_is_404(tmp_path, capsys):
    clock = Clock(0.0)
    svc, http, _ = make(tmp_path, svc_clock=clock, session_ttl_s=100.0)
    try:
        sid = new(http)
        clock.t = 50.0
        assert ask(http, sid)[0] == 200
        clock.t = 400.0
        assert ask(http, sid) == NOT_FOUND
    finally:
        http.stop()
        svc.close()


def test_full_table_gives_503_and_evicts_nobody(env):
    svc, http, _ = env
    svc.window.limit = 10_000                                                           # isolate the cap from the rate window
    ids = [new(http) for _ in range(MAX_SESSIONS)]
    assert len(svc.sessions) == MAX_SESSIONS
    status, body = http.call("POST", "/session", headers=BOB)
    assert status == 503 and body["error"]["code"] == "busy"
    assert set(svc.sessions) == set(ids)                                                # nothing evicted
    assert ask(http, ids[0])[0] == 200


def test_memory_routes_with_none_backend_respect_identity(env):
    _, http, _ = env
    assert http.call("GET", "/memory", headers=ALICE) == (200, {"memory": "disabled"})
    assert http.call("DELETE", "/memory", headers=ALICE) == (200, {"wiped": True})
    assert http.call("GET", "/memory")[0] == 401


def test_wipe_with_a_store_only_touches_the_callers_sessions(tmp_path, capsys):
    svc, http, _ = make(tmp_path, memory_backend="file")
    try:
        a, b = new(http), new(http, BOB)
        svc.sessions[a].preferences["k"] = "va"
        svc.sessions[b].preferences["k"] = "vb"
        assert http.call("DELETE", "/memory", headers=ALICE)[0] == 200
        assert svc.sessions[a].preferences == {} and svc.sessions[b].preferences == {"k": "vb"}
    finally:
        http.stop()
        svc.close()


# -- limits -------------------------------------------------------------------------------------------------------------

def test_post_session_counts_toward_the_30_per_minute_window(tmp_path, capsys):
    clock = Clock(1000.0)
    svc, http, llm = make(tmp_path, svc_clock=clock)
    try:
        sid = new(http)
        for _ in range(14):
            new(http)
        for _ in range(15):
            assert ask(http, sid)[0] == 200
        calls = len(llm.calls)
        status, body = http.call("POST", "/session", headers=ALICE)                    # the 31st request
        assert status == 429 and body["error"]["code"] == "rate_limited" and body["error"]["retry_after"] >= 1
        assert ask(http, sid)[0] == 429 and len(llm.calls) == calls                     # no model call when limited
        clock.t += 61
        assert ask(http, sid)[0] == 200 and new(http)
    finally:
        http.stop()
        svc.close()


def test_retry_after_header_on_rate_limit(env):
    svc, http, _ = env
    svc.window.limit = 1
    new(http)
    import urllib.error
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{http.port}/session", data=b"", method="POST",
                                 headers={**ALICE, "Content-Type": "application/json", "X-PSA-Client": "web"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 429 and int(e.value.headers["Retry-After"]) >= 1
    types = [(r["type"], r.get("limit"), r.get("user")) for r in svc.tracer.records if r["type"] == "limit"]
    assert types == [("limit", "rate_limited", "alice@example.com")]


def test_concurrent_second_question_gets_immediate_429_busy(tmp_path, capsys):
    started, release = threading.Event(), threading.Event()

    def slow(request):
        started.set()
        assert release.wait(20)
        return text_response(SOURCED)

    svc, http, llm = make(tmp_path, llm=ScriptedLLM([slow, text_response(SOURCED)]))
    out = {}
    try:
        sid, bsid = new(http), new(http, BOB)
        t = threading.Thread(target=lambda: out.update(first=ask(http, sid)))
        t.start()
        assert started.wait(10)
        import urllib.error
        import urllib.request
        req = urllib.request.Request(f"http://127.0.0.1:{http.port}/chat", method="POST", headers={
            **BOB, "Content-Type": "application/json", "X-PSA-Client": "web"},
            data=json.dumps({"session_id": bsid, "message": Q}).encode())
        with pytest.raises(urllib.error.HTTPError) as e:                                 # answers while the first still runs
            urllib.request.urlopen(req, timeout=10)
        assert e.value.code == 429 and e.value.headers["Retry-After"] == "5"
        assert json.loads(e.value.read())["error"]["code"] == "busy"
        assert len(llm.calls) == 1
        release.set()
        t.join(20)
        assert out["first"][0] == 200 and ask(http, bsid, BOB)[0] == 200
        assert svc.lock.acquire(blocking=False)                                          # lock released
        svc.lock.release()
    finally:
        release.set()
        http.stop()
        svc.close()


# -- user on every trace record -----------------------------------------------------------------------------------------

def test_every_trace_record_of_a_hosted_flow_carries_user(env, capsys):
    svc, http, _ = env
    sid = new(http)
    ask(http, sid)
    http.call("GET", "/memory", headers=ALICE)
    http.call("DELETE", "/memory", headers=ALICE)
    http.call("POST", "/session/end", {"session_id": sid}, ALICE)
    http.call("POST", "/chat", {"session_id": sid, "message": Q}, {**ALICE, "X-Goog-Authenticated-User-Email": "mallory@example.com"})
    recs = list(svc.tracer.records)
    assert recs and all(r.get("user") == "alice@example.com" for r in recs), [r["type"] for r in recs if "user" not in r]
    assert "identity_mismatch" in [r["type"] for r in recs]
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    assert lines and all(x["user"] == "alice@example.com" for x in lines)                # stdout sink too
    assert svc.tracer.user is None


def test_identity_mismatch_carries_its_own_user_not_the_running_callers(tmp_path, capsys):
    started, release = threading.Event(), threading.Event()

    def slow(request):
        started.set()
        release.wait(20)
        return text_response(SOURCED)

    svc, http, _ = make(tmp_path, llm=ScriptedLLM([slow]))
    try:
        sid = new(http)
        t = threading.Thread(target=lambda: ask(http, sid))
        t.start()
        assert started.wait(10)
        status, _ = http.call("GET", "/memory", headers={**BOB, "X-Goog-Authenticated-User-Email": "eve@example.com"})
        assert status == 401
        mismatch = [r for r in svc.tracer.records if r["type"] == "identity_mismatch"]
        assert [r["user"] for r in mismatch] == ["bob@example.com"]                      # not alice, whose question is running
        release.set()
        t.join(20)
    finally:
        release.set()
        http.stop()
        svc.close()


def test_expiry_flush_is_traced_as_the_sessions_owner(tmp_path, capsys):
    clock = Clock(0.0)
    svc, http, _ = make(tmp_path, svc_clock=clock, session_ttl_s=100.0)
    try:
        sid = new(http)
        ask(http, sid)
        clock.t = 500.0
        before = len(svc.tracer.records)
        new(http, BOB)                                                                   # expires alice's session under bob's call
        flushed = list(svc.tracer.records)[before:]
        assert all(r["user"] == "alice@example.com" for r in flushed)
    finally:
        http.stop()
        svc.close()


# -- local mode unchanged -----------------------------------------------------------------------------------------------

def test_local_mode_keeps_client_ids_and_has_no_session_route(tmp_path):
    cfg = with_overrides(load_config(env={}), trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="file",
                         llm_mode="mock")
    svc = Service(cfg, llm=ScriptedLLM([text_response(SOURCED)] * 3), err=io.StringIO())
    http = Http(svc)
    try:
        assert http.call("POST", "/chat", {"session_id": "mine", "message": Q})[0] == 200
        assert svc.sessions["mine"].owner is None and svc.window is None
        assert http.call("POST", "/session", headers={})[0] == 404
        assert http.call("POST", "/session/end", {"session_id": "ghost"}) == (200, {"ended": False, "session_id": "ghost"})
        assert http.call("POST", "/session/end", {"session_id": "mine"})[1]["ended"] is True
        assert all("user" not in r for r in svc.tracer.records)
    finally:
        http.stop()
        svc.close()


# -- architect follow-ups 1 to 4 ----------------------------------------------------------------------------------------

def test_followup1_malformed_key_does_not_drop_the_good_ones():
    bad = {**jwk(KEY, "bad"), "x": "!!!not-base64!!!"}
    clock = Clock()
    v = verifier(clock, Fetcher(keys=[bad, jwk(KEY)]))
    assert v.verify(token())["email"] == "Alice@Example.com"


@pytest.mark.parametrize("claims", [{"exp": float("nan")}, {"iat": float("nan")}, {"exp": float("inf")}, {"iat": float("-inf")}])
def test_followup2_non_finite_exp_and_iat_are_rejected(claims):
    # json.dumps emits NaN / Infinity, which json.loads accepts: the verifier must still refuse them
    with pytest.raises(JwtError):
        verifier(Clock()).verify(token(**claims))


@pytest.mark.parametrize("aud", [
    "psa", "/projects/abc/locations/europe-west1/services/psa", "/projects/1/locations/r/services/", "projects/1/locations/r/services/s",
    "/projects/1/locations/r/services/s/extra", " /projects/1/locations/r/services/s"])
def test_followup4_iap_audience_format_is_checked_when_hosted(aud):
    with pytest.raises(ConfigError, match="iap_audience"):
        load_config(env={"PSA_HOSTED": "1", "PSA_IAP_AUDIENCE": aud})
    assert load_config(env={"PSA_HOSTED": "1", "PSA_IAP_AUDIENCE": AUD}).iap_audience == AUD
    assert load_config(env={"PSA_IAP_AUDIENCE": aud}).hosted is False                  # not checked when hosted is off
