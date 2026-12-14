"""HTTP API end to end (AC-29, AC-30, AC-17, AC-18, NFR-10, D6): `python -m poker_assistant serve` as a real subprocess with
PSA_LLM=mock on an ephemeral port (PSA_PORT=0), the fake stdio memory server, temp stores, no key. Each test starts the
server and stops it in the same test (`finally`), then checks that the port is closed and no memory server process is left."""
import json
import os
import select
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
FAKE = ROOT / "tests" / "fixtures" / "fake_memory_server.py"
TIMEOUT = 60


def child_env(tmp_path, backend="mcp", **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "PSA_", "POKER_ASSISTANT_"))}
    env.update(PYTHONPATH=str(ROOT / "src"), HOME=str(tmp_path / "home"), PSA_LLM="mock", PSA_MEMORY_BACKEND=backend,
               PSA_MEMORY_FILE=str(tmp_path / "memory.jsonl"), PSA_TRACE_DIR=str(tmp_path / "traces"),
               PSA_MCP_COMMAND=sys.executable, PSA_MCP_ARGS=str(FAKE), PSA_HOST="127.0.0.1", PSA_PORT="0")
    env.update(extra)
    return env


class Server:
    def __init__(self, env):
        self.proc = subprocess.Popen([sys.executable, "-m", "poker_assistant", "serve"], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=ROOT)
        self.port = None
        deadline = time.monotonic() + TIMEOUT
        line = ""
        while time.monotonic() < deadline and self.proc.poll() is None:
            if select.select([self.proc.stdout], [], [], 0.5)[0]:
                line = self.proc.stdout.readline()
                break
        assert "Serving on http://127.0.0.1:" in line, line
        self.port = int(line.split("http://127.0.0.1:")[1].split(" ")[0])

    def call(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def stop(self, sig=signal.SIGTERM):
        code = None
        if self.proc.poll() is None:
            self.proc.send_signal(sig)
            try:
                code = self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        else:
            code = self.proc.returncode
        _, err = self.proc.communicate(timeout=10)
        return code, err

    def port_closed(self):
        with socket.socket() as s:
            s.settimeout(1)
            return s.connect_ex(("127.0.0.1", self.port)) != 0


def pids(tmp_path):
    f = tmp_path / "memory.jsonl.connects"
    return [int(x) for x in f.read_text().split()] if f.exists() else []


def gone(pid, wait=30.0):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_serve_health_chat_memory_session_and_clean_stop(tmp_path):
    srv = Server(child_env(tmp_path))
    stopped = False
    try:
        status, health = srv.call("GET", "/health")
        assert status == 200 and health["status"] == "ok" and health["llm"] == "mock" and health["mcp"] == "up"
        assert health["tables"] == "ok" and "key" not in json.dumps(health).lower()
        assert pids(tmp_path) == []                                           # /health never spawns the memory server
        status, body = srv.call("POST", "/chat", {"session_id": "e2e", "message": "remember that I play NL50"})
        assert status == 200 and "**Answer:**" in body["reply"] and body["behavior"] == "answer"
        assert srv.call("POST", "/chat", {"session_id": "e2e", "message": "x" * 4001})[0] == 400
        assert srv.call("POST", "/chat", raw=b"{oops")[0] == 400
        assert srv.call("GET", "/memory")[1]["preferences"] == {"game": "NL50"}
        assert srv.call("POST", "/session/end", {"session_id": "e2e"}) == (200, {"ended": True, "session_id": "e2e"})
        assert len(pids(tmp_path)) == 1                                       # one connection for the whole process (AC-18)
        assert srv.call("DELETE", "/memory") == (200, {"wiped": True})
        assert srv.call("GET", "/memory")[1] == {"preferences": {}, "recent_hands": [], "study_log": []}
        code, err = srv.stop()
        stopped = True
        assert code == 0 and "Traceback" not in err
    finally:
        if not stopped:
            srv.stop()
    assert srv.port_closed()
    assert all(gone(p) for p in pids(tmp_path))                               # memory server stopped with the API (D6)


def test_memory_written_through_the_api_survives_in_another_process(tmp_path):
    env = child_env(tmp_path)
    srv = Server(env)
    try:
        srv.call("POST", "/chat", {"session_id": "p", "message": "remember that I prefer NL100"})
        srv.call("POST", "/session/end", {"session_id": "p"})
    finally:
        srv.stop()
    r = subprocess.run([sys.executable, "-m", "poker_assistant", "memory"], capture_output=True, text=True, env=env,
                       cwd=ROOT, timeout=TIMEOUT)
    assert r.returncode == 0 and json.loads(r.stdout)["preferences"] == {"game": "NL100"}
    assert all(gone(p) for p in pids(tmp_path))


def test_open_sessions_are_flushed_on_sigterm(tmp_path):
    env = child_env(tmp_path, "file")
    srv = Server(env)
    try:
        srv.call("POST", "/chat", {"session_id": "t", "message": "remember that I play NL50"})
        code, err = srv.stop(signal.SIGTERM)
    finally:
        srv.stop()
    assert code == 0 and srv.port_closed() and "Traceback" not in err
    assert '"game=NL50"' in (tmp_path / "memory.jsonl").read_text().replace("pref:", "") or "game=NL50" in (
        tmp_path / "memory.jsonl").read_text()


def test_sigint_stops_with_130_and_no_leftovers(tmp_path):
    srv = Server(child_env(tmp_path))
    try:
        srv.call("POST", "/chat", {"session_id": "i", "message": "what is a flush draw?"})
        ready = time.monotonic() + TIMEOUT                      # readiness poll: the server answers /health before SIGINT
        while time.monotonic() < ready and srv.call("GET", "/health")[0] != 200:
            time.sleep(0.2)
        code, err = srv.stop(signal.SIGINT)
    finally:
        srv.stop()
    assert code == 130 and "Traceback" not in err and srv.port_closed()
    assert all(gone(p) for p in pids(tmp_path))


def test_missing_memory_server_degrades_and_health_says_so(tmp_path):
    env = child_env(tmp_path, PSA_MCP_COMMAND="/nonexistent/command-xyz", PSA_MCP_ARGS="")
    srv = Server(env)
    try:
        assert srv.call("GET", "/health")[1]["mcp"] == "up"                   # lazy: nothing has failed yet
        srv.call("POST", "/chat", {"session_id": "d", "message": "remember that I play NL50"})
        assert srv.call("GET", "/health")[1]["mcp"] == "degraded"
        assert srv.call("GET", "/memory")[1]["preferences"] == {"game": "NL50"}
    finally:
        _, err = srv.stop()
    assert err.count("memory server unavailable, using the local memory file") == 1 and "Traceback" not in err


def test_live_mode_without_key_serves_503_and_health_no_key(tmp_path):
    srv = Server(child_env(tmp_path, "file", PSA_LLM="live"))
    try:
        assert srv.call("GET", "/health")[1]["llm"] == "no_key"
        status, body = srv.call("POST", "/chat", {"session_id": "k", "message": "hi"})
        assert status == 503 and "No Anthropic API key found" in body["error"]["message"]
    finally:
        srv.stop()
    assert srv.port_closed()


def test_port_in_use_is_a_readable_error_exit_1(tmp_path):
    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        r = subprocess.run([sys.executable, "-m", "poker_assistant", "serve"], capture_output=True, text=True, timeout=TIMEOUT,
                           env=child_env(tmp_path, "file", PSA_PORT=str(port)), cwd=ROOT)
    assert r.returncode == 1 and f"cannot listen on 127.0.0.1:{port}" in r.stderr and "Traceback" not in r.stderr


def test_smoke_script_passes_and_leaves_nothing_on_the_port(tmp_path):
    with socket.socket() as s:                                                # a free port chosen now, released before use
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = child_env(tmp_path, "file", PSA_PORT=str(port))
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "smoke_test.py")], capture_output=True, text=True, env=env,
                       cwd=ROOT, timeout=TIMEOUT)
    assert r.returncode == 0 and "SMOKE PASS" in r.stdout and "GET /health -> 200" in r.stdout and f"port {port} free" in r.stdout
    with socket.socket() as s:
        s.settimeout(1)
        assert s.connect_ex(("127.0.0.1", port)) != 0
    assert subprocess.run(["pgrep", "-f", "poker_assistant serve"], capture_output=True).returncode == 1
