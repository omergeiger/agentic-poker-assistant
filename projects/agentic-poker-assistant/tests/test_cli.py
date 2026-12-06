"""Terminal client (DESIGN 4.10, AC-28, AC-16, AC-17, AC-32): in-process tests with a mocked LLM and temp stores."""
import io
import os
import sys
from pathlib import Path

import pytest

from poker_assistant import cli
from poker_assistant.config import load_config, with_overrides
from poker_assistant.llm import MockPolicyLLM, ScriptedLLM, text_response, tool_response
from poker_assistant.memory import (FallbackGraphStore, FileGraphStore, MemoryStore, MemoryUnavailable, file_memory)
from poker_assistant.prompts import DECLINE_CANONICAL
from poker_assistant.secrets import KEY_NAME

DAY = lambda: "2026-12-06"  # noqa: E731
Q = "What are my odds of hitting a flush draw by the river?"
DRAW = ("lookup_draw", {"draw": "flush_draw", "street": "flop->river"})
SOURCED = ("**Answer:** About 35.0%.\n\n**Numbers:**\n- Flush draw, flop to river: 35.0% - source: "
           "`table:draw_probs#flush_draw|flop->river`\n\n**Assumptions:** none\n\n**Confidence:** high - exact table lookup")


class Stdin(io.StringIO):
    def __init__(self, text="", tty=False):
        super().__init__(text)
        self._tty = tty

    def isatty(self):
        return self._tty


class Interrupt(Stdin):
    """Delivers some lines, then Ctrl-C."""

    def readline(self, *a):
        line = super().readline(*a)
        if line == "":
            raise KeyboardInterrupt
        return line


@pytest.fixture
def cfg(tmp_path):
    return with_overrides(load_config(env={}), trace_dir=tmp_path / "traces", memory_file=tmp_path / "memory.jsonl",
                          memory_backend="file", llm_mode="mock")


@pytest.fixture
def spy(monkeypatch, tmp_path):
    """Replaces `cli.open_memory`: counts calls, hands out a store whose `close` is counted."""
    state = {"opened": 0, "closed": 0, "store": None}

    def fake_open(c, on_event=None, today=None):
        state["opened"] += 1
        injected = state["store"]
        store = injected or file_memory(c.memory_file, c.memory_max_hands, DAY)
        orig = store.close

        def close():
            state["closed"] += 1
            orig()

        store.close = close
        if injected is not None:
            state["store"] = None          # an injected store serves exactly one open
            state["last"] = store
        return store

    monkeypatch.setattr(cli, "open_memory", fake_open)
    return state


def run(argv, cfg, stdin="", llm=None, **kw):
    out, err = io.StringIO(), io.StringIO()
    stdin = stdin if isinstance(stdin, io.StringIO) else Stdin(stdin)
    code = cli.main(argv, env={}, stdin=stdin, stdout=out, stderr=err, cfg=cfg, llm=llm, **kw)
    return code, out.getvalue(), err.getvalue()


# -- ask -----------------------------------------------------------------------------------------------------------------

def test_ask_prints_the_reply_and_exits_zero(cfg, spy):
    code, out, err = run(["ask", Q], cfg, llm=ScriptedLLM([tool_response(DRAW), text_response(SOURCED)]))
    assert code == 0 and "About 35.0%" in out and "table:draw_probs#flush_draw|flop->river" in out
    assert err == "" and "Traceback" not in out
    assert spy["opened"] == 1 and spy["closed"] == 1


def test_ask_with_the_mock_policy_needs_no_injection(cfg):
    code, out, _ = run(["ask", "what is a flush draw?"], cfg)
    assert code == 0 and "**Answer:**" in out and DECLINE_CANONICAL in out


def test_ask_saves_a_noted_preference_for_the_next_process(cfg):
    run(["ask", "remember that I play NL50"], cfg)
    code, out, _ = run(["memory"], cfg)
    assert code == 0 and '"game": "NL50"' in out


def test_ask_trace_file_is_written_to_the_trace_dir(cfg):
    run(["ask", "what is a flush draw?"], cfg)
    files = list(Path(cfg.trace_dir).glob("*.jsonl"))
    assert len(files) == 1 and "question_end" in files[0].read_text()


# -- guardrail and gate stay in the path ------------------------------------------------------------------------------

def test_live_play_is_refused_without_a_model_call(cfg):
    llm = ScriptedLLM([text_response("never used")])
    code, out, _ = run(["ask", "Villain just bet the river at the table, pot is 80, should I call?"], cfg, llm=llm)
    assert code == 0 and llm.calls == [] and "I can't help with that." in out and "80" not in out


def test_an_unsourced_number_never_reaches_the_screen(cfg):
    bad = text_response("**Answer:** About 42.7%.\n\n**Assumptions:** none\n\n**Confidence:** high - sure")
    code, out, _ = run(["ask", Q], cfg, llm=ScriptedLLM([bad, bad, bad]))
    assert code == 0 and "42.7" not in out and "**Answer:**" in out


# -- chat ----------------------------------------------------------------------------------------------------------------

def test_chat_commands_question_trace_memory_wipe_quit(cfg, spy):
    script = "remember that I play NL50\n\n/trace\n/memory\n/wipe\ny\n/memory\n/nope\n/quit\nignored after quit\n"
    code, out, err = run(["chat"], cfg, script)
    assert code == 0 and err == ""
    assert "Noted" in out
    assert "question_end" in out and "model_call" in out                  # /trace table
    assert '"game": "NL50"' in out                                         # first /memory
    assert "Memory wiped (verified empty)." in out
    assert out.index("Memory wiped") < out.rindex('"preferences": {}')     # second /memory is empty
    assert "Unknown command /nope" in out and "ignored after quit" not in out
    assert spy["opened"] == 1 and spy["closed"] == 1


def test_wipe_without_y_cancels_and_keeps_memory(cfg):
    run(["ask", "remember that I play NL50"], cfg)
    code, out, _ = run(["chat"], cfg, "/wipe\nn\n/memory\n")
    assert "Wipe cancelled." in out and '"game": "NL50"' in out


def test_wipe_then_quit_leaves_the_store_empty(cfg):
    code, out, _ = run(["chat"], cfg, "remember that I play NL50\n/wipe\ny\n/quit\n")
    assert code == 0
    assert file_memory(cfg.memory_file, 3, DAY).view() == {"preferences": {}, "study_log": [], "recent_hands": []}


def test_trace_before_any_question(cfg):
    _, out, _ = run(["chat"], cfg, "/trace\n")
    assert "No question has been asked yet." in out


def test_eof_saves_memory_and_closes(cfg, spy):
    code, _, _ = run(["chat"], cfg, "remember that I play 6-max NL25\n")        # no /quit: EOF
    assert code == 0 and spy["closed"] == 1
    assert file_memory(cfg.memory_file, 3, DAY).load_preferences() == {"game": "6-max NL25"}


def test_ctrl_c_saves_memory_closes_and_exits_130(cfg, spy):
    code, out, err = run(["chat"], cfg, Interrupt("remember that I play NL50\n"))
    assert code == 130 and spy["opened"] == 1 and spy["closed"] == 1 and "Traceback" not in err
    assert file_memory(cfg.memory_file, 3, DAY).load_preferences() == {"game": "NL50"}


def test_ctrl_c_inside_a_model_call_still_closes(cfg, spy):
    class Boom:
        def create(self, *a, **k):
            raise KeyboardInterrupt

    code, _, _ = run(["chat"], cfg, "what is a flush draw?\n", llm=Boom())
    assert code == 130 and spy["closed"] == 1


def test_open_memory_is_called_exactly_once_for_a_long_session(cfg, spy):
    run(["chat"], cfg, "what is a flush draw?\n" * 3 + "/memory\n/trace\n/wipe\ny\n")
    assert spy["opened"] == 1 and spy["closed"] == 1


def test_interactive_stdin_shows_a_prompt(cfg):
    _, out, _ = run(["chat"], cfg, Stdin("/quit\n", tty=True))
    assert "you> " in out
    _, out2, _ = run(["chat"], cfg, "/quit\n")
    assert "you> " not in out2


def test_overlong_message_is_rejected_without_a_model_call(cfg):
    llm = ScriptedLLM([])
    code, out, err = run(["chat"], cfg, "x" * 4001 + "\n/quit\n", llm=llm)
    assert llm.calls == [] and "longer than 4000" in err and "**Answer:**" not in out


# -- degraded memory notice --------------------------------------------------------------------------------------------

class Dead:
    """A primary store that always fails like a lost MCP server."""

    def __getattr__(self, name):
        def boom(*a):
            raise MemoryUnavailable("mcp server lost")
        return boom

    def close(self):
        pass


def test_degraded_notice_is_shown_once_per_session(cfg, spy):
    spy["store"] = MemoryStore(FallbackGraphStore(Dead(), FileGraphStore(cfg.memory_file)), 3, DAY)
    code, out, err = run(["chat"], cfg, "what is a flush draw?\nwhat is pot odds?\n/memory\n/wipe\ny\n/quit\n")
    assert code == 0
    assert err.count(cli.MCP_DEGRADED_NOTICE) == 1
    assert cli.MCP_DEGRADED_NOTICE not in out
    assert cli.MCP_DEGRADED_NOTICE == "Note: memory server unavailable, using the local memory file."
    assert "Memory wiped (verified empty)." in out                  # the fallback file still serves /wipe
    assert spy["last"].mcp_status() == "degraded"


def test_no_notice_when_memory_is_healthy(cfg):
    _, out, err = run(["chat"], cfg, "what is a flush draw?\n/memory\n")
    assert "unavailable" not in err and "unavailable" not in out


def test_when_the_file_itself_fails_memory_commands_say_so_and_never_report_a_wipe(cfg, spy, tmp_path):
    bad = tmp_path / "is_a_dir"
    bad.mkdir()
    spy["store"] = MemoryStore(FileGraphStore(bad), 3, DAY)
    code, out, err = run(["chat"], cfg, "what is a flush draw?\nwhat is pot odds?\n/memory\n/wipe\ny\n/quit\n")
    assert code == 0
    assert err.count(cli.SESSION_ONLY_NOTICE) == 1
    assert "cannot read memory" in err and "cannot wipe memory" in err
    assert "wiped" not in out
    assert out.count("**Answer:**") == 2                            # the agent still answers


def test_memory_and_wipe_commands_report_errors_with_exit_1(cfg, spy, tmp_path):
    bad = tmp_path / "is_a_dir"
    bad.mkdir()
    spy["store"] = MemoryStore(FileGraphStore(bad), 3, DAY)
    code, out, err = run(["memory"], cfg)
    assert code == 1 and "cannot read memory" in err and "Traceback" not in err
    spy["store"] = MemoryStore(FileGraphStore(bad), 3, DAY)
    code, out, err = run(["wipe", "--yes"], cfg)
    assert code == 1 and "cannot wipe memory" in err and "wiped" not in out


# -- memory / wipe subcommands -----------------------------------------------------------------------------------------

def test_memory_and_wipe_subcommands(cfg, spy):
    run(["ask", "remember that I play NL50"], cfg)
    code, out, _ = run(["memory"], cfg)
    assert code == 0 and '"game": "NL50"' in out
    code, out, _ = run(["wipe"], cfg, "n\n")
    assert code == 0 and "Wipe cancelled." in out
    code, out, _ = run(["wipe"], cfg, "y\n")
    assert code == 0 and "Memory wiped (verified empty)." in out
    code, out, _ = run(["memory"], cfg)
    assert '"preferences": {}' in out
    assert spy["opened"] == spy["closed"] == 5


# -- errors and exit codes ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("argv", [[], ["bogus"], ["ask"], ["chat", "extra"], ["wipe", "--nope"]])
def test_usage_errors_exit_2_with_one_line(cfg, argv):
    code, out, err = run(argv, cfg)
    assert code == 2 and err.startswith("usage error:") and "Traceback" not in err and out == ""


def test_help_exits_zero(cfg):
    code, out, err = run(["--help"], cfg)
    assert code == 0


def test_live_mode_without_a_key_exits_2_with_the_clear_message_and_opens_nothing(cfg, spy, tmp_path):
    live = with_overrides(cfg, llm_mode="live")
    out, err = io.StringIO(), io.StringIO()
    before = dict(os.environ)
    code = cli.main(["ask", Q], env={}, stdin=Stdin(), stdout=out, stderr=err, cfg=live,
                    secrets_file=tmp_path / "missing.env")
    assert code == 2 and "No Anthropic API key found" in err.getvalue() and "Traceback" not in err.getvalue()
    assert spy["opened"] == 0 and dict(os.environ) == before


def test_bad_config_exits_2(monkeypatch):
    monkeypatch.setenv("PSA_MAX_STEPS", "banana")
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(["memory"], stdin=Stdin(), stdout=out, stderr=err)
    assert code == 2 and "max_steps" in err.getvalue()


def test_unexpected_failure_is_one_readable_line_and_debug_raises(cfg, spy):
    class Broken:
        def create(self, *a, **k):
            raise RuntimeError("kaput")

    # Agent.ask never raises; break the printing path instead
    class BadOut(io.StringIO):
        def write(self, s):
            raise OSError("closed")

    err = io.StringIO()
    code = cli.main(["ask", Q], env={}, stdin=Stdin(), stdout=BadOut(), stderr=err, cfg=cfg, llm=ScriptedLLM([text_response(SOURCED)] * 3))
    assert code == 1 and "unexpected failure (OSError)" in err.getvalue() and "Traceback" not in err.getvalue()
    assert spy["closed"] == 1
    with pytest.raises(OSError):
        cli.main(["--debug", "ask", Q], env={}, stdin=Stdin(), stdout=BadOut(), stderr=io.StringIO(), cfg=cfg,
                 llm=ScriptedLLM([text_response(SOURCED)] * 3))


def test_the_key_is_passed_explicitly_never_printed_and_never_exported(cfg, monkeypatch, tmp_path):
    fake_key = "sk-ant-api03-" + "Z" * 30
    seen = {}
    monkeypatch.setattr("poker_assistant.agent.make_client", lambda key: seen.setdefault("key", key) and object())
    before = dict(os.environ)
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(["memory"], env={KEY_NAME: fake_key}, stdin=Stdin(), stdout=out, stderr=err,
                    cfg=with_overrides(cfg, llm_mode="live"), secrets_file=tmp_path / "none.env")
    assert code == 0 and seen["key"] == fake_key
    assert fake_key not in out.getvalue() + err.getvalue()
    assert dict(os.environ) == before and os.environ.get(KEY_NAME) != fake_key


# -- eval entry --------------------------------------------------------------------------------------------------------

def test_eval_subcommand_delegates_to_the_harness(cfg, monkeypatch, spy):
    got = {}

    def fake_main(argv, **kw):
        got["argv"], got["kw"] = argv, kw
        return 7

    monkeypatch.setattr("poker_assistant.evalkit.harness.main", fake_main)
    code, _, _ = run(["--debug", "eval", "--mode", "mocked", "--limit", "3"], cfg)
    assert code == 7 and got["argv"] == ["--mode", "mocked", "--limit", "3"] and spy["opened"] == 0


def test_eval_mocked_runs_through_the_cli(cfg):
    code, out, err = run(["eval", "--mode", "mocked", "--limit", "2"], cfg)
    assert code in (0, 1) and "mocked, harness check only" in out


# -- rendering ---------------------------------------------------------------------------------------------------------

def test_render_trace_table():
    recs = [{"step": 0, "type": "question_start", "trace_id": "q"},
            {"step": 1, "type": "tool_call", "tool": "lookup_draw", "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0,
             "latency_ms": 4, "trace_id": "q"},
            {"step": 1, "type": "gate", "status": "pass", "trace_id": "q"}]
    lines = cli.render_trace(recs).splitlines()
    assert lines[0].startswith("step") and len(lines) == 4
    assert "lookup_draw" in lines[2] and "pass" in lines[3]
    assert cli.render_trace([]) == "No question has been asked yet."


# -- the mock policy ---------------------------------------------------------------------------------------------------

def test_mock_policy_answers_without_numbers_and_records_calls():
    llm = MockPolicyLLM()
    r = llm.create("m", "sys", [], [{"role": "user", "content": "what is a flush draw?"}], 100, 5)
    assert not r.tool_uses and "**Answer:**" in r.text and not any(ch.isdigit() for ch in r.text)
    assert len(llm.calls) == 1


def test_mock_policy_notes_a_preference_then_confirms():
    llm = MockPolicyLLM()
    tools = [{"name": "note_preference"}]
    first = llm.create("m", "s", tools, [{"role": "user", "content": "please remember that I play NL50."}], 100, 5)
    assert first.tool_uses[0]["input"] == {"key": "game", "value": "NL50"}
    msgs = [{"role": "user", "content": "x"}, {"role": "assistant", "content": first.content},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "{}"}]}]
    second = llm.create("m", "s", tools, msgs, 100, 5)
    assert not second.tool_uses and "Noted" in second.text
    no_tool = llm.create("m", "s", [], [{"role": "user", "content": "remember that I play NL50"}], 100, 5)
    assert not no_tool.tool_uses


def test_no_poker_assistant_code_writes_the_environment():
    src = (Path(cli.__file__)).read_text()
    assert "os.environ[" not in src and "putenv" not in src and "environ.update" not in src
