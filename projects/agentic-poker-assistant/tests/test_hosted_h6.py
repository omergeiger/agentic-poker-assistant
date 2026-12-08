"""Hosted H6 (DESIGN_HOSTED 12.1, 7.2, 14 U-web): the web chat page. Mocked LLM, no network, no browser; the JavaScript is
checked statically (no node in the test plan)."""
import io
import re
import urllib.error
import urllib.request

import pytest

from poker_assistant import web
from poker_assistant.api import HOSTED_NOTICE, Service
from poker_assistant.config import load_config, with_overrides
from poker_assistant.llm import ScriptedLLM, text_response
from test_hosted_h1 import AUD, Http, SOURCED, Clock, verifier
from test_hosted_h2 import ALICE, ask, new


def get(http, path="/", headers=ALICE):
    req = urllib.request.Request(f"http://127.0.0.1:{http.port}{path}", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


@pytest.fixture
def env(tmp_path, capsys):
    cfg = with_overrides(load_config(env={}), trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="none",
                         llm_mode="mock", hosted=True, iap_audience=AUD, trace_sink="stdout")
    svc = Service(cfg, llm=ScriptedLLM([text_response(SOURCED)] * 10), err=io.StringIO(), verifier=verifier(Clock()))
    http = Http(svc)
    yield svc, http
    http.stop()
    svc.close()


def test_page_is_served_with_security_headers_and_fresh_nonce(env):
    _, http = env
    s1, h1, b1 = get(http)
    s2, h2, b2 = get(http)
    assert s1 == s2 == 200 and h1["Content-Type"].startswith("text/html")
    assert h1["X-Content-Type-Options"] == "nosniff" and h1["Cache-Control"] == "no-store"
    n1, n2 = (re.search(r"nonce-([\w-]+)", h["Content-Security-Policy"]).group(1) for h in (h1, h2))
    assert n1 != n2 and f'nonce="{n1}"' in b1 and n1 not in b2
    csp = h1["Content-Security-Policy"]
    for part in ("default-src 'none'", "connect-src 'self'", "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'"):
        assert part in csp
    assert len(re.findall(r'nonce="', b1)) == 2                          # one style, one script, both nonced


def test_notice_is_in_the_fixed_top_bar_before_the_conversation(env):
    _, http = env
    _, _, body = get(http)
    import html
    bar = re.search(r'<div id="notice"[^>]*>(.*?)</div>', body).group(1)
    assert html.unescape(bar) == HOSTED_NOTICE
    assert body.index('id="notice"') < body.index('id="log"') < body.index('id="q"')
    assert "position:sticky" in web.CSS and "top:0" in web.CSS


def test_page_needs_the_verified_identity(env):
    _, http = env
    status, _, body = get(http, headers={})
    assert status == 401 and "<script" not in body
    assert get(http, headers={"x-goog-iap-jwt-assertion": "garbage"})[0] == 401


def test_page_is_not_served_in_local_mode(tmp_path):
    cfg = with_overrides(load_config(env={}), trace_dir=tmp_path / "t", memory_file=tmp_path / "m.jsonl", memory_backend="file",
                         llm_mode="mock")
    svc = Service(cfg, err=io.StringIO())
    http = Http(svc)
    try:
        assert get(http, headers={})[0] == 404
    finally:
        http.stop()
        svc.close()


def test_page_script_is_static_safe_and_self_contained():
    js, page = web.JS, web.render_page("n", "x").decode()
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "localStorage",
                "sessionStorage", "indexedDB", "document.cookie"):
        assert bad not in js and bad not in page
    assert not re.search(r"https?://|//cdn|<link|<img|src=|@import", page)
    assert "textContent" in js and 'method: "POST"' in js
    assert '"X-PSA-Client": "web"' in js and '"Content-Type": "application/json"' in js
    assert "/session" in js and "/chat" in js and "/session/end" not in js


def test_page_honors_retry_after_without_automatic_retry():
    js = web.JS
    assert 'headers.get("Retry-After")' in js
    assert "holdOff(wait)" in js and "service_budget_exceeded" in js         # 503 budget: message plus the header's time
    assert "r.status === 429" in js and "r.status === 404" in js and "r.status === 503" in js and "r.status === 401" in js
    assert "opaqueredirect" in js and "notjson" in js                       # expired IAP redirect and non-JSON bodies
    assert "sid = null" in js                                               # 404: forget the session, point at the button
    assert "setInterval" in js and "fetch(" in js and js.count("fetch(") == 1   # one call site, never from a timer


def test_reply_markup_is_never_html_inserted():
    page = web.render_page("<b>notice</b>", "n").decode()
    assert "&lt;b&gt;notice&lt;/b&gt;" in page and "<b>notice</b>" not in page


def test_notice_is_only_in_the_session_field_and_never_in_answer_text(env):
    _, http = env
    status, body = http.call("POST", "/session", headers=ALICE)
    assert status == 201 and body["notice"] == HOSTED_NOTICE
    status, reply = ask(http, body["session_id"])
    assert status == 200 and "notice" not in reply and "Notice:" not in reply["reply"]


def test_page_does_not_change_other_routes(env):
    _, http = env
    sid = new(http)
    assert ask(http, sid)[0] == 200
    assert get(http, "/health", headers={})[0] == 200
    assert get(http, "/nothing")[0] == 404
    assert get(http, "/nothing", headers={})[0] == 401


def test_enter_to_send_ignores_ime_composition():
    assert 'ev.key === "Enter" && !ev.shiftKey && !ev.isComposing' in web.JS
