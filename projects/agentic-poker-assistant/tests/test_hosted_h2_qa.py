"""QA additions for hosted H2 (architect follow-up d): the foreign-id 404 is byte-identical to the nonexistent-id 404 on the
wire (raw body bytes, status, content-type, content-length), for /chat and /session/end. Mocked LLM, loopback only, server
stopped in the fixture (D6)."""
import json
import urllib.error
import urllib.request

import pytest

from test_hosted_h2 import ALICE, BOB, Q, ask, env, new  # noqa: F401  (env is a fixture)


def raw(http, path, body, headers):
    req = urllib.request.Request(f"http://127.0.0.1:{http.port}{path}", method="POST", data=json.dumps(body).encode(),
                                 headers={**headers, "Content-Type": "application/json", "X-PSA-Client": "web"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), r.headers.get("Content-Type"), r.headers.get("Content-Length")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Type"), e.headers.get("Content-Length")


@pytest.mark.parametrize("path,make_body", [
    ("/chat", lambda sid: {"session_id": sid, "message": Q}),
    ("/session/end", lambda sid: {"session_id": sid}),
])
def test_foreign_and_missing_id_404_are_byte_identical_on_the_wire(env, path, make_body):
    svc, http, llm = env
    sid = new(http)
    foreign = raw(http, path, make_body(sid), BOB)
    missing = raw(http, path, make_body("x" * len(sid)), BOB)
    garbage = raw(http, path, make_body("my-own-id"), BOB)
    assert foreign[0] == 404
    assert foreign == missing == garbage                          # status, bytes, content-type, content-length
    assert b"alice" not in foreign[1].lower() and sid.encode() not in foreign[1]
    assert llm.calls == [] and ask(http, sid)[0] == 200           # owner untouched
