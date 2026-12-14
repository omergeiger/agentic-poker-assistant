"""CLI end to end through `subprocess` (AC-28, AC-16, AC-17, AC-18, AC-19, FR-39): `python -m poker_assistant` with
PSA_LLM=mock, the fake stdio memory server, temp stores, no key. Every call has a timeout; every server is checked gone (D6)."""
import json
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
FAKE = ROOT / "tests" / "fixtures" / "fake_memory_server.py"
TIMEOUT = 60


def child_env(tmp_path, backend="mcp", **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "PSA_", "POKER_ASSISTANT_"))}
    env.update(PYTHONPATH=str(ROOT / "src"), HOME=str(tmp_path / "home"), PSA_LLM="mock", PSA_MEMORY_BACKEND=backend,
               PSA_MEMORY_FILE=str(tmp_path / "memory.jsonl"), PSA_TRACE_DIR=str(tmp_path / "traces"),
               PSA_MCP_COMMAND=sys.executable, PSA_MCP_ARGS=str(FAKE))
    env.update(extra)
    return env


def cli(args, env, stdin="", timeout=TIMEOUT):
    return subprocess.run([sys.executable, "-m", "poker_assistant", *args], input=stdin, capture_output=True, text=True,
                          env=env, cwd=ROOT, timeout=timeout)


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


def test_ask_single_shot(tmp_path):
    r = cli(["ask", "what is a flush draw?"], child_env(tmp_path, "file"))
    assert r.returncode == 0 and "**Answer:**" in r.stdout and "Traceback" not in r.stderr + r.stdout


def test_usage_error_exit_2_no_traceback(tmp_path):
    r = cli(["frobnicate"], child_env(tmp_path, "file"))
    assert r.returncode == 2 and "usage error" in r.stderr and "Traceback" not in r.stderr
    assert cli(["ask"], child_env(tmp_path, "file")).returncode == 2


def test_chat_session_commands(tmp_path):
    script = "remember that I play NL50\nwhat is pot odds?\n/trace\n/memory\n/wipe\ny\n/memory\n/quit\n"
    r = cli(["chat"], child_env(tmp_path, "file"), script)
    assert r.returncode == 0 and "Traceback" not in r.stderr
    assert "question_end" in r.stdout and '"game": "NL50"' in r.stdout and "Memory wiped (verified empty)." in r.stdout
    assert r.stdout.rstrip().endswith("}")                               # the last thing printed is the empty /memory view


def test_memory_persists_across_two_processes_through_the_mcp_server(tmp_path):
    env = child_env(tmp_path)
    first = cli(["chat"], env, "remember that I play NL50\n/quit\n")
    assert first.returncode == 0 and first.stderr == ""
    second = cli(["memory"], env)
    assert second.returncode == 0 and json.loads(second.stdout)["preferences"] == {"game": "NL50"}
    assert len(pids(tmp_path)) == 2                                      # one connection per process (AC-18)
    assert all(gone(p) for p in pids(tmp_path))                           # no server left behind (D6)
    assert '"game=NL50"' in (tmp_path / "memory.jsonl").read_text().replace("pref:", "") or "pref:game=NL50" in (
        tmp_path / "memory.jsonl").read_text()


def test_wipe_subcommand_through_the_mcp_server(tmp_path):
    env = child_env(tmp_path)
    cli(["ask", "remember that I play NL50"], env)
    r = cli(["wipe", "--yes"], env)
    assert r.returncode == 0 and "verified empty" in r.stdout
    view = json.loads(cli(["memory"], env).stdout)
    assert view == {"preferences": {}, "recent_hands": [], "study_log": []}
    assert all(gone(p) for p in pids(tmp_path))


def test_missing_server_degrades_with_one_notice_and_memory_still_persists(tmp_path):
    env = child_env(tmp_path, PSA_MCP_COMMAND="/nonexistent/command-xyz", PSA_MCP_ARGS="")
    r = cli(["chat"], env, "remember that I play NL50\nwhat is pot odds?\n/memory\n/quit\n")
    assert r.returncode == 0 and "Traceback" not in r.stderr
    assert r.stderr.count("memory server unavailable, using the local memory file") == 1
    assert '"game": "NL50"' in r.stdout
    again = cli(["memory"], env)
    assert json.loads(again.stdout)["preferences"] == {"game": "NL50"}


def test_live_mode_without_a_key_is_a_readable_error(tmp_path):
    r = cli(["ask", "what is a flush draw?"], child_env(tmp_path, "file", PSA_LLM="live"))
    assert r.returncode == 2 and "No Anthropic API key found" in r.stderr and "Traceback" not in r.stderr


def test_eval_entry_runs_the_mocked_harness(tmp_path):
    r = cli(["eval", "--mode", "mocked", "--limit", "1"], child_env(tmp_path, "file"), timeout=120)
    assert r.returncode in (0, 1) and "mocked, harness check only" in r.stdout


def test_ctrl_c_saves_memory_stops_the_server_and_exits_130(tmp_path):
    env = child_env(tmp_path)
    p = subprocess.Popen([sys.executable, "-m", "poker_assistant", "chat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, env=env, cwd=ROOT)
    try:
        p.stdin.write("remember that I play NL50\n")
        p.stdin.flush()
        seen, deadline = "", time.monotonic() + TIMEOUT
        while "Noted" not in seen and time.monotonic() < deadline:
            if select.select([p.stdout], [], [], 1.0)[0]:
                seen += p.stdout.readline()
        assert "Noted" in seen
        time.sleep(0.5)                                         # let the REPL return to its prompt before SIGINT
        p.send_signal(signal.SIGINT)
        code = p.wait(timeout=TIMEOUT)
    finally:
        if p.poll() is None:
            p.kill()
        p.communicate(timeout=10)
    assert code == 130
    assert json.loads(cli(["memory"], env).stdout)["preferences"] == {"game": "NL50"}
    assert all(gone(x) for x in pids(tmp_path))
