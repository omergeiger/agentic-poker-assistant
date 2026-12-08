"""QA additions for hosted increment H0 (DESIGN_HOSTED 11.1: AC-18b, AC-38, AC-39, AC-45 H0 part). Real HTTP on port 0
(always shut down), mocked LLM, no key, no network, no node."""
import io
import json
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from poker_assistant.api import Service, make_server
from poker_assistant.config import load_config, with_overrides
from poker_assistant.memory import open_memory

FAKE_KEY = "sk-" + "ant-api03-" + "Z" * 24


@pytest.fixture
def cfg(tmp_path):
    return with_overrides(load_config(env={}), trace_dir=tmp_path / "traces", memory_file=tmp_path / "data" / "memory.jsonl",
                          memory_backend="none", llm_mode="mock")


class Http:
    def __init__(self, service):
        self.server = make_server(service, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


def test_ac38_over_real_http_memory_wipe_health_with_none(cfg, tmp_path):
    err = io.StringIO()
    svc = Service(cfg, err=err)
    h = Http(svc)
    try:
        assert h.call("GET", "/memory") == (200, {"memory": "disabled"})
        assert h.call("DELETE", "/memory") == (200, {"wiped": True})
        code, body = h.call("GET", "/health")
        assert code == 200 and body["mcp"] == "off"
    finally:
        h.stop()
        svc.close()
    assert "unavailable" not in err.getvalue().lower()
    assert not (tmp_path / "data").exists()


def test_ac18b_file_backend_opens_no_mcp_and_no_process(cfg, monkeypatch):
    import poker_assistant.mcp_client as mc

    def boom(*a, **k):
        raise AssertionError("no MCP client and no process with memory_backend=file")
    monkeypatch.setattr(mc, "MCPClient", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    store = open_memory(with_overrides(cfg, memory_backend="file"))
    assert store is not None
    s = Service(with_overrides(cfg, memory_backend="file"), err=io.StringIO())
    try:
        assert s.health()[1]["mcp"] == "off"
        assert s.chat({"session_id": "f", "message": "What is a flush draw?"})[0] == 200
    finally:
        s.close()


def test_ac45_stdout_sink_full_flow_no_secret_cookie_or_authorization(cfg, tmp_path, capsys):
    c = with_overrides(cfg, trace_sink="stdout")
    svc = Service(c, err=io.StringIO())
    try:
        code, _ = svc.chat({"session_id": "s1", "message": f"Authorization: Bearer {FAKE_KEY} Cookie: sid=abc what is a flush draw?"})
        assert code == 200
        svc.end_session({"session_id": "s1"})
    finally:
        svc.close()
    cap = capsys.readouterr()
    lines = [l for l in cap.out.splitlines() if l.strip()]
    assert lines
    for l in lines:
        json.loads(l)                                  # every stdout line is one valid JSON record
    for stream in (cap.out, cap.err):
        assert FAKE_KEY not in stream
    assert not (tmp_path / "traces").exists()
