"""Hosted H1 + H7 (DESIGN_HOSTED 3.5, 13, 14 U-identity): IAP JWT verification and identity plumbing. Tokens are signed with
a locally generated EC P-256 key injected through a fake key fetcher; no network, no key, mocked LLM."""
import base64
import io
import json
import threading
import time
import urllib.error
import urllib.request

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from poker_assistant.api import Service, make_server
from poker_assistant.config import ConfigError, load_config, with_overrides
from poker_assistant.identity import verified_email
from poker_assistant.jwt_verify import IAP_ISSUER, MIN_REFETCH_S, JwtError, JwtVerifier
from poker_assistant.session import Session
from poker_assistant.llm import ScriptedLLM, text_response

AUD = "/projects/123/locations/europe-west1/services/psa"
NOW = 1_800_000_000.0
Q = "What are my odds of hitting a flush draw by the river?"
KEY = ec.generate_private_key(ec.SECP256R1())
OTHER = ec.generate_private_key(ec.SECP256R1())


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def jwk(priv, kid="k1"):
    n = priv.public_key().public_numbers()
    return {"kty": "EC", "crv": "P-256", "alg": "ES256", "kid": kid, "use": "sig",
            "x": b64(n.x.to_bytes(32, "big")), "y": b64(n.y.to_bytes(32, "big"))}


def token(priv=KEY, header=None, sign=True, **claims):
    c = {"iss": IAP_ISSUER, "aud": AUD, "iat": NOW - 10, "exp": NOW + 300, "email": "Alice@Example.com"}
    c.update(claims)
    c = {k: v for k, v in c.items() if v is not None}
    h = {"alg": "ES256", "kid": "k1", "typ": "JWT"}
    h.update(header or {})
    signing = f"{b64(json.dumps(h).encode())}.{b64(json.dumps(c).encode())}"
    if not sign:
        return signing + "."
    r, s = decode_dss_signature(priv.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{signing}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


class Fetcher:
    def __init__(self, keys=None, fail=False):
        self.keys, self.fail, self.calls = keys if keys is not None else [jwk(KEY)], fail, 0

    def __call__(self):
        self.calls += 1
        if self.fail:
            raise OSError("network down")
        return self.keys


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


def verifier(clock, fetch=None):
    return JwtVerifier(AUD, fetch or Fetcher(), clock)


# -- jwt_verify ---------------------------------------------------------------------------------------------------------

def test_valid_token(clock):
    claims = verifier(clock).verify(token())
    assert claims["email"] == "Alice@Example.com"


@pytest.mark.parametrize("tok", [
    token(priv=OTHER),                                  # bad signature (signed by another key under the same kid)
    token(aud="/projects/1/locations/x/services/y"),    # wrong aud
    token(iss="https://accounts.google.com"),           # wrong iss
    token(exp=NOW - 31, iat=NOW - 400),                 # expired
    token(iat=NOW + 120, exp=NOW + 300),                # iat in the future
    token(iat=NOW - 4000, exp=NOW + 300),               # lifetime too long
    token(exp=None),                                    # no exp
    token(header={"alg": "none"}, sign=False),          # alg none
    token(header={"alg": "HS256"}),                     # other alg
    token(header={"kid": "unknown"}),                   # unknown kid
    token(header={"kid": None}),                        # no kid
    "", "abc", "a.b.c", "a.b", token()[:-6] + "AAAAAA",  # malformed or tampered
])
def test_rejected_tokens(clock, tok):
    with pytest.raises(JwtError):
        verifier(clock).verify(tok)


def test_skew_is_allowed(clock):
    assert verifier(clock).verify(token(exp=NOW - 29, iat=NOW - 300))
    assert verifier(clock).verify(token(iat=NOW + 29, exp=NOW + 300))


def test_alg_rejected_before_any_key_use(clock):
    f = Fetcher()
    with pytest.raises(JwtError):
        verifier(clock, f).verify(token(header={"alg": "none"}, sign=False))
    assert f.calls == 0


def test_key_fetch_failure_fails_closed(clock):
    with pytest.raises(JwtError):
        verifier(clock, Fetcher(fail=True)).verify(token())


def test_empty_or_malformed_key_set_fails_closed(clock):
    with pytest.raises(JwtError):
        verifier(clock, Fetcher(keys=[])).verify(token())
    with pytest.raises(JwtError):
        verifier(clock, Fetcher(keys=[{"kid": "k1", "kty": "RSA"}, {"nope": 1}])).verify(token())


def test_stale_keys_keep_verifying_while_fetch_fails(clock):
    f = Fetcher()
    v = verifier(clock, f)
    v.verify(token())
    f.fail = True
    clock.t += 2 * 3600                                  # cache older than 1 hour, refresh attempted and failing
    assert v.verify(token(iat=clock.t - 10, exp=clock.t + 300))
    assert f.calls == 2


def test_refresh_is_bounded_for_unknown_kid_burst(clock):
    f = Fetcher()
    v = verifier(clock, f)
    for _ in range(50):
        with pytest.raises(JwtError):
            v.verify(token(header={"kid": "nope"}))
    assert f.calls == 1
    clock.t += MIN_REFETCH_S
    with pytest.raises(JwtError):
        v.verify(token(header={"kid": "nope"}))
    assert f.calls == 2


def test_failed_fetch_burst_is_bounded(clock):
    f = Fetcher(fail=True)
    v = verifier(clock, f)
    for _ in range(20):
        with pytest.raises(JwtError):
            v.verify(token())
    assert f.calls == 1


def test_known_kid_does_not_refetch(clock):
    f = Fetcher()
    v = verifier(clock, f)
    for _ in range(5):
        v.verify(token())
    assert f.calls == 1


def test_key_rotation_picks_up_new_kid(clock):
    f = Fetcher()
    v = verifier(clock, f)
    v.verify(token())
    f.keys = [jwk(KEY), jwk(OTHER, "k2")]
    clock.t += MIN_REFETCH_S
    assert v.verify(token(priv=OTHER, header={"kid": "k2"}, iat=clock.t - 10, exp=clock.t + 300))


def test_empty_audience_refused():
    with pytest.raises(ValueError):
        JwtVerifier("")


# -- identity -----------------------------------------------------------------------------------------------------------

class Headers(dict):
    """Case-insensitive stand-in for http.client.HTTPMessage."""
    def __init__(self, **kw):
        super().__init__({k.lower().replace("_", "-"): v for k, v in kw.items()})

    def get(self, k, d=None):
        return super().get(k.lower(), d)

    def __getitem__(self, k):
        return super().__getitem__(k.lower())

    def get_all(self, k):
        v = self.get(k)
        return None if v is None else [v]


def test_identity_lowercases_email(clock):
    h = Headers(x_goog_iap_jwt_assertion=token())
    assert verified_email(h, verifier(clock)) == "alice@example.com"


@pytest.mark.parametrize("email", [None, "", "not-an-email", "a b@c.de", 5, "x" * 250 + "@e.com", "a@b@c.de"])
def test_bad_email_claim(clock, email):
    h = Headers(x_goog_iap_jwt_assertion=token(email=email))
    assert verified_email(h, verifier(clock)) is None


def test_unsigned_header_alone_is_not_identity(clock):
    assert verified_email(Headers(x_goog_authenticated_user_email="accounts.google.com:alice@example.com"), verifier(clock)) is None
    assert verified_email(Headers(), verifier(clock)) is None


@pytest.mark.parametrize("value", ["accounts.google.com:alice@example.com", "ACCOUNTS.GOOGLE.COM:Alice@Example.com",
                                   "alice@example.com"])
def test_matching_unsigned_header_accepted(clock, value):
    h = Headers(x_goog_iap_jwt_assertion=token(), x_goog_authenticated_user_email=value)
    assert verified_email(h, verifier(clock)) == "alice@example.com"


def test_mismatching_unsigned_header_rejected(clock):
    seen = []
    h = Headers(x_goog_iap_jwt_assertion=token(), x_goog_authenticated_user_email="accounts.google.com:mallory@example.com")
    assert verified_email(h, verifier(clock), lambda email: seen.append(email)) is None
    assert seen == ["alice@example.com"]


def test_verifier_exception_fails_closed(clock):
    class Boom:
        def verify(self, t):
            raise RuntimeError("x")
    assert verified_email(Headers(x_goog_iap_jwt_assertion=token()), Boom()) is None


# -- config -------------------------------------------------------------------------------------------------------------

def test_config_defaults_local():
    cfg = load_config(env={})
    assert cfg.hosted is False and cfg.iap_audience == ""


def test_hosted_needs_audience():
    with pytest.raises(ConfigError, match="iap_audience"):
        load_config(env={"PSA_HOSTED": "1"})
    cfg = load_config(env={"PSA_HOSTED": "1", "PSA_IAP_AUDIENCE": AUD})
    assert cfg.hosted and cfg.iap_audience == AUD
    assert load_config(env={"PSA_HOSTED": "false"}).hosted is False
    with pytest.raises(ConfigError, match="hosted"):
        load_config(env={"PSA_HOSTED": "maybe"})


# -- service over real HTTP ---------------------------------------------------------------------------------------------

SOURCED = ("**Answer:** About 35.0%.\n\n**Numbers:**\n- Flush draw, flop to river: 35.0% - source: "
           "`table:draw_probs#flush_draw|flop->river`\n\n**Assumptions:** none\n\n**Confidence:** high - exact table lookup")


class Http:
    def __init__(self, service):
        self.server = make_server(service, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def call(self, method, path, body=None, headers=None, json_ct=True, client=True):
        h = dict(headers or {})
        if method == "POST":
            if json_ct:
                h["Content-Type"] = "application/json"
            if client:
                h["X-PSA-Client"] = "web"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


@pytest.fixture
def hosted(tmp_path, clock):
    cfg = with_overrides(load_config(env={}), trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="none",
                         llm_mode="mock", hosted=True, iap_audience=AUD, trace_sink="stdout")
    llm = ScriptedLLM([text_response(SOURCED)] * 10)
    svc = Service(cfg, llm=llm, err=io.StringIO(), verifier=verifier(clock))
    svc.sessions["s1"] = Session(session_id="s1", owner="alice@example.com")    # H2: hosted sessions are server-issued; seed one for alice
    svc._touched["s1"] = svc._clock()
    http = Http(svc)
    yield svc, http, llm
    http.stop()
    svc.close()


def good(**kw):
    return {"x-goog-iap-jwt-assertion": token(**kw)}


def chat(http, headers, **kw):
    return http.call("POST", "/chat", {"session_id": "s1", "message": Q}, headers, **kw)


def test_valid_jwt_serves_and_traces_user(hosted):
    svc, http, llm = hosted
    status, body = chat(http, good())
    assert status == 200 and body["reply"]
    assert llm.calls
    recs = [r for r in svc.tracer.records if r["type"] == "question_start"]
    assert recs and all(r["user"] == "alice@example.com" for r in svc.tracer.records if r["trace_id"].startswith("q-"))
    assert svc.tracer.user is None                      # not left set between requests


def test_other_user_gets_own_trace_user(hosted):
    svc, http, _ = hosted
    chat(http, good())
    bob = http.call("POST", "/session", headers=good(email="Bob@example.com"))[1]["session_id"]
    http.call("POST", "/chat", {"session_id": bob, "message": Q}, good(email="Bob@example.com"))
    users = {r["user"] for r in svc.tracer.records if r["type"] == "question_start"}
    assert users == {"alice@example.com", "bob@example.com"}


@pytest.mark.parametrize("headers", [
    {},
    {"x-goog-authenticated-user-email": "accounts.google.com:alice@example.com"},
    {"x-goog-iap-jwt-assertion": "garbage"},
    {"x-goog-iap-jwt-assertion": token(priv=OTHER)},
    {"x-goog-iap-jwt-assertion": token(aud="/projects/9/locations/x/services/y")},
    {"x-goog-iap-jwt-assertion": token(iss="https://evil.example")},
    {"x-goog-iap-jwt-assertion": token(exp=NOW - 100, iat=NOW - 200)},
    {"x-goog-iap-jwt-assertion": token(header={"alg": "none"}, sign=False)},
    {"x-goog-iap-jwt-assertion": token(header={"kid": "unknown"})},
    {"x-goog-iap-jwt-assertion": token(email=None)},
])
def test_unauthenticated_gets_identical_401_and_no_model_call(hosted, headers):
    svc, http, llm = hosted
    first = chat(http, {"x-goog-iap-jwt-assertion": "x"})
    status, body = chat(http, headers)
    assert (status, body) == first == (401, {"error": {"code": "unauthenticated", "message": "authentication required"}})
    assert llm.calls == []
    assert list(svc.sessions) == ["s1"]                 # nothing created by an unauthenticated request


def test_mismatching_unsigned_header_401_and_traced(hosted):
    svc, http, llm = hosted
    status, body = chat(http, {**good(), "X-Goog-Authenticated-User-Email": "accounts.google.com:mallory@example.com"})
    assert status == 401 and body["error"]["code"] == "unauthenticated"
    assert llm.calls == []
    assert [r["type"] for r in svc.tracer.records] == ["identity_mismatch"]
    assert "mallory" not in json.dumps(list(svc.tracer.records))
    status, _ = chat(http, {**good(), "X-Goog-Authenticated-User-Email": "ACCOUNTS.GOOGLE.COM:ALICE@example.com"})
    assert status == 200


def test_key_fetch_failure_over_http_fails_closed(tmp_path, clock):
    cfg = with_overrides(load_config(env={}), trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="none",
                         llm_mode="mock", hosted=True, iap_audience=AUD)
    llm = ScriptedLLM([text_response(SOURCED)])
    svc = Service(cfg, llm=llm, err=io.StringIO(), verifier=verifier(clock, Fetcher(fail=True)))
    http = Http(svc)
    try:
        assert chat(http, good())[0] == 401
        assert http.call("GET", "/memory", headers=good())[0] == 401
        assert llm.calls == []
    finally:
        http.stop()
        svc.close()


def test_all_routes_need_identity_except_health(hosted):
    _, http, _ = hosted
    for method, path in [("GET", "/memory"), ("DELETE", "/memory"), ("POST", "/session/end"), ("GET", "/nope"), ("POST", "/chat")]:
        assert http.call(method, path, {"session_id": "s1"} if method == "POST" else None)[0] == 401, (method, path)
    assert http.call("GET", "/memory", headers=good())[0] == 200


def test_health_open_and_minimal(hosted):
    _, http, _ = hosted
    status, body = http.call("GET", "/health")
    assert status == 200 and set(body) == {"status"} and body["status"] in ("ok", "degraded")


def test_csrf_rule_before_identity(hosted):
    svc, http, llm = hosted
    for kw in ({"json_ct": False}, {"client": False}):
        status, body = chat(http, good(), **kw)
        assert status == 400 and body["error"]["code"] == "bad_request"
    assert chat(http, {}, client=False)[0] == 400       # rule applies before identity (DESIGN_HOSTED 2, step 1)
    assert llm.calls == []
    assert http.call("GET", "/memory", headers=good())[0] == 200   # GET needs no custom header


def test_service_chat_without_user_fails_closed(hosted):
    svc, _, llm = hosted
    assert svc.chat({"session_id": "s", "message": Q})[0] == 401
    assert llm.calls == []


# -- local mode unchanged -----------------------------------------------------------------------------------------------

def test_local_mode_ignores_headers_and_needs_no_custom_header(tmp_path):
    cfg = with_overrides(load_config(env={}), trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="file",
                         llm_mode="mock")
    assert cfg.hosted is False
    svc = Service(cfg, llm=ScriptedLLM([text_response(SOURCED)]), err=io.StringIO())
    assert svc.verifier is None and svc.authenticate(Headers(x_goog_iap_jwt_assertion="junk")) is None
    http = Http(svc)
    try:
        status, body = http.call("POST", "/chat", {"session_id": "s1", "message": Q}, json_ct=False, client=False,
                                 headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:evil@example.com"})
        assert status == 200
        status, body = http.call("GET", "/health")
        assert {"model", "mcp", "tables", "version", "llm"} <= set(body)
        assert all("user" not in r for r in svc.tracer.records)
    finally:
        http.stop()
        svc.close()
