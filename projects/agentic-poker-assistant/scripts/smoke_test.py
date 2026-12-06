"""Smoke test (DESIGN section 10, AC-30, NFR-10, D6): start `serve` with the mock LLM, check `GET /health` and one
`POST /chat`, always stop the server, then verify nothing listens on the port any more.

Usage: `PSA_LLM=mock .venv/bin/python scripts/smoke_test.py` (the port comes from PSA_PORT, default 8787).
Exit 0 when every check passed and the port is free afterwards, 1 otherwise. Memory and trace files go to a temp dir.
The API key is never read here; the server always runs in mock mode.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST = "127.0.0.1"
START_TIMEOUT_S = 30.0


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, port)) == 0


def request(port: int, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://{HOST}:{port}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait_ready(port: int, proc: subprocess.Popen) -> None:
    end = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"server exited early with code {proc.returncode}")
        if listening(port):
            return
        time.sleep(0.1)
    raise RuntimeError("server did not start listening in time")


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def main() -> int:
    port = int(os.environ.get("PSA_PORT", "8787"))
    if listening(port):
        print(f"FAIL: something already listens on {HOST}:{port}; stop it or set PSA_PORT", file=sys.stderr)
        return 1
    tmp = tempfile.mkdtemp(prefix="psa-smoke-")
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env.update(PSA_LLM="mock", PSA_HOST=HOST, PSA_PORT=str(port), PSA_MEMORY_FILE=f"{tmp}/memory.jsonl",
               PSA_TRACE_DIR=f"{tmp}/traces", PYTHONPATH=str(ROOT / "src"))
    proc = subprocess.Popen([sys.executable, "-m", "poker_assistant", "serve"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failures: list[str] = []
    try:
        wait_ready(port, proc)
        status, health = request(port, "GET", "/health")
        print(f"GET /health -> {status} {json.dumps(health)}")
        if status != 200 or health.get("status") != "ok" or health.get("llm") != "mock":
            failures.append("health check failed")
        status, chat = request(port, "POST", "/chat", {"session_id": "smoke", "message": "What is a flush draw?"})
        reply = chat.get("reply", "")
        print(f"POST /chat -> {status} behavior={chat.get('behavior')} reply_chars={len(reply)}")
        if status != 200 or "**Answer:**" not in reply or "**Confidence:**" not in reply:
            failures.append("chat reply missing the answer format")
    except Exception as e:  # noqa: BLE001 - report one readable line, still stop the server below
        failures.append(f"{type(e).__name__}: {e}")
    finally:
        stop(proc)
        shutil.rmtree(tmp, ignore_errors=True)
    deadline = time.monotonic() + 5
    while listening(port) and time.monotonic() < deadline:
        time.sleep(0.1)
    free = not listening(port)
    if not free:
        failures.append(f"port {port} is still in use after stopping the server")
    print(f"server stopped (exit {proc.returncode}); port {port} {'free' if free else 'still in use'}")
    for f in failures:
        print(f"FAIL: {f}", file=sys.stderr)
    print("SMOKE " + ("FAIL" if failures else "PASS"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
