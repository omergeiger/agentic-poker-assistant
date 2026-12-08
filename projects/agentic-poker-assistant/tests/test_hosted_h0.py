"""Hosted increment H0 (DESIGN_HOSTED 13, A18 proposal section 6): `memory_backend: none`, `trace_sink`, `mcp: off` health and
the bounded `Tracer.records`. Mocked LLM, temp dirs, no network, no node, no key."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from poker_assistant import api, cli
from poker_assistant.agent import Agent, build_agent
from poker_assistant.api import Service
from poker_assistant.config import ConfigError, load_config, with_overrides
from poker_assistant.llm import MockPolicyLLM
from poker_assistant.memory import file_memory, open_memory
from poker_assistant.session import Session, memory_block
from poker_assistant.trace import MAX_RECORDS, Tracer

ROOT = Path(__file__).resolve().parent.parent
FAKE_KEY = "sk-" + "ant-api03-" + "Q" * 24
REMEMBER = "Please remember that I play NL50 cash."


@pytest.fixture
def cfg(tmp_path):
    return with_overrides(load_config(env={}), trace_dir=tmp_path / "traces", memory_file=tmp_path / "data" / "memory.jsonl",
                          memory_backend="none", llm_mode="mock")


@pytest.fixture
def svc(cfg):
    s = Service(cfg, err=io.StringIO())
    yield s
    s.close()


# -- U-1 config ---------------------------------------------------------------------------------------------------------

def test_default_backend_and_sink_unchanged():
    c = load_config(env={})
    assert c.memory_backend == "mcp" and c.trace_sink == "file"


def test_none_backend_from_env_and_empty_mcp_command_allowed():
    c = load_config(env={"PSA_MEMORY_BACKEND": "none", "PSA_MCP_COMMAND": " "})
    assert c.memory_backend == "none"
    with pytest.raises(ConfigError):
        load_config(env={"PSA_MEMORY_BACKEND": "mcp", "PSA_MCP_COMMAND": " "})


def test_unknown_backend_and_sink_rejected():
    with pytest.raises(ConfigError, match="memory_backend"):
        load_config(env={"PSA_MEMORY_BACKEND": "redis"})
    with pytest.raises(ConfigError, match="trace_sink"):
        load_config(env={"PSA_TRACE_SINK": "syslog"})


@pytest.mark.parametrize("sink", ["file", "stdout", "both"])
def test_trace_sink_values_and_env_override(sink):
    assert load_config(env={"PSA_TRACE_SINK": sink}).trace_sink == sink


# -- U-2 open_memory ----------------------------------------------------------------------------------------------------

def test_open_memory_none_returns_none_and_builds_no_client(cfg, monkeypatch, tmp_path):
    import poker_assistant.mcp_client as mc

    def boom(*a, **k):
        raise AssertionError("MCPClient must not be constructed")
    monkeypatch.setattr(mc, "MCPClient", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    assert open_memory(cfg) is None
    assert not (tmp_path / "data").exists()


# -- U-3 agent with no store --------------------------------------------------------------------------------------------

def test_agent_without_store_keeps_preferences_in_session_only(cfg):
    agent = build_agent(cfg, llm=MockPolicyLLM())
    assert agent.memory is None and agent.memory_enabled is False
    s = Session("a")
    agent.ask(s, REMEMBER)
    assert "NL50" in memory_block(s)
    agent.end_session(s)                               # writes nothing, raises nothing
    assert not memory_block(Session("b"))
    assert not [r for r in agent.tracer.records if r["type"] == "memory"]


def test_memory_enabled_true_for_file_backend(cfg):
    agent = Agent(with_overrides(cfg, memory_backend="file"), None, None, Tracer(), memory=None)
    assert agent.memory_enabled is True


# -- U-4 tracer sinks and bound -----------------------------------------------------------------------------------------

def test_stdout_sink_one_json_line_per_record_redacted_no_file(tmp_path, capsys):
    t = Tracer(tmp_path / "tr", secret="hunter2hunter2", sink="stdout")
    t.record("s", "q-1", "question_start", text=f"hello {FAKE_KEY} hunter2hunter2")
    t.record("s", "q-1", "question_end")
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    recs = [json.loads(l) for l in lines]
    assert [r["type"] for r in recs] == ["question_start", "question_end"]
    assert FAKE_KEY not in lines[0] and "hunter2" not in lines[0] and "[REDACTED]" in recs[0]["text"]
    assert not (tmp_path / "tr").exists()


def test_both_sink_writes_stdout_and_file(tmp_path, capsys):
    t = Tracer(tmp_path / "tr", sink="both")
    t.record("s", "q", "plan")
    assert len(capsys.readouterr().out.splitlines()) == 1
    assert len(list((tmp_path / "tr").glob("*.jsonl"))) == 1


def test_file_sink_prints_nothing(tmp_path, capsys):
    Tracer(tmp_path / "tr").record("s", "q", "plan")
    assert capsys.readouterr().out == ""
    assert len(list((tmp_path / "tr").glob("*.jsonl"))) == 1


def test_invalid_sink_rejected():
    with pytest.raises(ValueError):
        Tracer(sink="nowhere")


def test_records_are_bounded_and_keep_the_newest():
    t = Tracer()
    for i in range(MAX_RECORDS + 50):
        t.record("s", f"q{i}", "plan")
    assert len(t.records) == MAX_RECORDS
    assert t.records[-1]["trace_id"] == f"q{MAX_RECORDS + 49}" and t.records[0]["trace_id"] == "q50"


def test_build_agent_uses_the_configured_sink(cfg, capsys):
    agent = build_agent(with_overrides(cfg, trace_sink="stdout"), llm=MockPolicyLLM())
    agent.tracer.record("s", "q", "plan")
    assert json.loads(capsys.readouterr().out.strip())["type"] == "plan"


# -- IT-A / IT-B / IT-C API ---------------------------------------------------------------------------------------------

def test_api_memory_routes_with_none(svc, cfg, tmp_path):
    assert svc.get_memory() == (200, {"memory": "disabled"})
    assert svc.wipe_memory() == (200, {"wiped": True})
    assert svc._err.getvalue() == ""                                  # no "unavailable" notice
    assert not (tmp_path / "data").exists() and not cfg.memory_file.exists()


def test_api_health_mcp_off_for_none_and_file(svc, cfg, tmp_path):
    status, body = svc.health()
    assert status == 200 and body["mcp"] == "off" and body["status"] == "ok"
    f = Service(with_overrides(cfg, memory_backend="file"), err=io.StringIO())
    try:
        assert f.health()[1]["mcp"] == "off"
    finally:
        f.close()


def test_api_preference_lives_in_session_only(svc):
    code, _ = svc.chat({"session_id": "A", "message": REMEMBER})[0], None
    assert code == 200 and "NL50" in memory_block(svc.sessions["A"])
    assert svc.end_session({"session_id": "A"})[1]["ended"] is True
    assert svc.chat({"session_id": "B", "message": "What is a flush draw?"})[0] == 200
    assert memory_block(svc.sessions["B"]) == ""
    assert svc.chat({"session_id": "A", "message": "What is a flush draw?"})[0] == 200
    assert "NL50" not in memory_block(svc.sessions["A"])              # a new session after the end has no preference


def test_api_no_memory_process_or_client_with_none(cfg, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no subprocess may start")
    monkeypatch.setattr(subprocess, "Popen", boom)
    s = Service(cfg, err=io.StringIO())
    try:
        assert s.chat({"session_id": "x", "message": "What is a flush draw?"})[0] == 200
        assert s.end_session({"session_id": "x"})[0] == 200
    finally:
        s.close()
        s.close()                                                      # idempotent with no store


def test_api_no_key_live_mode_with_none_backend(cfg, tmp_path):
    s = Service(with_overrides(cfg, llm_mode="live"), env={}, secrets_file=tmp_path / "none.env", err=io.StringIO())
    try:
        assert s.health()[1]["llm"] == "no_key" and s.health()[1]["mcp"] == "off"
        assert s.get_memory()[0] == 200
    finally:
        s.close()


# -- CLI ----------------------------------------------------------------------------------------------------------------

def run_cli(args, cfg, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(args, env={}, stdin=io.StringIO(stdin), stdout=out, stderr=err, cfg=cfg)
    return code, out.getvalue(), err.getvalue()


def test_cli_memory_and_wipe_say_disabled_and_exit_zero(cfg, tmp_path):
    for args in (["memory"], ["wipe"], ["wipe", "--yes"]):
        code, out, err = run_cli(args, cfg)
        assert code == 0 and "disabled" in out and err == ""
    assert not (tmp_path / "data").exists()


def test_cli_chat_commands_with_none(cfg):
    code, out, err = run_cli(["chat"], cfg, stdin=f"{REMEMBER}\n/memory\n/wipe\n/quit\n")
    assert code == 0 and out.count("Persistent memory is disabled") == 2 and "Erase all" not in out
    assert "unavailable" not in err


# -- E2E (subprocess, mock LLM, timeout) --------------------------------------------------------------------------------

def test_e2e_chat_with_none_backend_creates_no_data_and_prints_json_traces(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "PSA_"))}
    env.update(PYTHONPATH=str(ROOT / "src"), HOME=str(tmp_path / "home"), PSA_LLM="mock", PSA_MEMORY_BACKEND="none",
               PSA_TRACE_SINK="stdout", PSA_MEMORY_FILE=str(tmp_path / "data" / "memory.jsonl"),
               PSA_TRACE_DIR=str(tmp_path / "data" / "traces"))
    r = subprocess.run([sys.executable, "-m", "poker_assistant", "chat"], input="/memory\n/wipe\nwhat is a flush draw?\n/quit\n",
                       capture_output=True, text=True, env=env, cwd=ROOT, timeout=60)
    assert r.returncode == 0 and "Traceback" not in r.stderr and r.stdout.count("Persistent memory is disabled") == 2
    assert not (tmp_path / "data").exists()
    jsons = [json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")]
    assert jsons and {"question_start", "question_end"} <= {j["type"] for j in jsons}
