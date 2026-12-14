"""Terminal client (DESIGN 4.10, FR-33, FR-35, ADR-17, ADR-18): `chat`, `ask`, `serve`, `memory`, `wipe` and `eval`.

One `Runtime` per process: it builds the agent (live mode loads the key through `secrets.py` and passes it explicitly,
nothing is written to `os.environ`), calls `open_memory` exactly once, and closes the store on every way out (normal
exit, `/quit`, EOF, Ctrl-C, an error). The guardrail and the output gate stay inside `Agent.ask`; this module only reads
lines, prints replies and words the notices. The "memory server unavailable" notice is shown once per process.

Exit codes: 0 ok, 1 runtime failure, 2 usage, config or missing key, 130 Ctrl-C. No tracebacks unless `--debug`.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Mapping, TextIO

from .agent import Agent, Reply, build_agent
from .config import Config, ConfigError, load_config
from .llm import MockPolicyLLM
from .memory import MemoryStoreError, MemoryStore, open_memory, tracer_sink
from .secrets import DEFAULT_SECRETS_FILE, NoApiKeyError
from .session import Session
from .trace import Tracer

MAX_MESSAGE_CHARS = 4000
MCP_DEGRADED_NOTICE = "Note: memory server unavailable, using the local memory file."
SESSION_ONLY_NOTICE = "Note: persistent memory is unavailable, this session's memory will not be saved."
HELP = "Commands: /memory (show saved memory), /wipe (erase saved memory), /trace (last question), /quit"
EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_INTERRUPT = 0, 1, 2, 130


def _new_session_id() -> str:
    return "cli-" + uuid.uuid4().hex[:8]


class CliUsageError(Exception):
    """A bad command line; `main` prints it and returns exit code 2."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # argparse would print usage and exit itself; main turns this into exit code 2
        raise CliUsageError(message)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="poker_assistant", description="Poker study assistant (NL Hold'em 6-max 100bb cash)")
    p.add_argument("--debug", action="store_true", help="show tracebacks")
    sub = p.add_subparsers(dest="command", required=True, parser_class=_Parser)
    sub.add_parser("chat", help="interactive session")
    ask = sub.add_parser("ask", help="ask one question and exit")
    ask.add_argument("question", help="the question, in quotes")
    serve = sub.add_parser("serve", help="HTTP API in the foreground (Ctrl-C stops it)")
    serve.add_argument("--host", help="bind address (default PSA_HOST or 127.0.0.1)")
    serve.add_argument("--port", type=int, help="port (default PSA_PORT or 8787; 0 picks a free port)")
    sub.add_parser("memory", help="show what is saved")
    wipe = sub.add_parser("wipe", help="erase saved memory")
    wipe.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    sub.add_parser("eval", help="golden-set evaluation (arguments follow, see eval --help)", add_help=False)
    return p


class Runtime:
    """Agent, tracer and the one memory store of this process, plus the once-only notices."""

    def __init__(self, cfg: Config, agent: Agent, memory: MemoryStore | None, err: TextIO):
        self.cfg, self.agent, self.memory, self._err = cfg, agent, memory, err
        self._said: set[str] = set()
        self._closed = False

    @classmethod
    def start(cls, cfg: Config, err: TextIO, env: Mapping[str, str] | None, llm=None,
              secrets_file: Path | None = DEFAULT_SECRETS_FILE) -> "Runtime":
        if llm is None and cfg.llm_mode == "mock":
            llm = MockPolicyLLM()
        agent = build_agent(cfg, llm=llm, env=env, secrets_file=secrets_file)   # live: the key check happens here
        memory = open_memory(cfg, tracer_sink(agent.tracer))                    # exactly once per process
        agent.memory = memory
        return cls(cfg, agent, memory, err)

    def notice_once(self, session: Session | None = None) -> None:
        """Say each memory notice at most once for the process (stderr, so reply text on stdout stays clean)."""
        if self.memory is not None and self.memory.memory_degraded and "mcp" not in self._said:
            self._said.add("mcp")
            print(MCP_DEGRADED_NOTICE, file=self._err)
        if session is not None and session.memory_degraded and "session" not in self._said:
            self._said.add("session")
            print(SESSION_ONLY_NOTICE, file=self._err)

    def close(self) -> None:
        """Stop the memory server (idempotent). Called on every exit path."""
        if not self._closed:
            self._closed = True
            if self.memory is not None:
                self.memory.close()

    def finish(self, session: Session) -> None:
        """Save memory at the end of a session, never raising."""
        try:
            self.agent.end_session(session)
        finally:
            self.notice_once(session)


# -- output helpers -----------------------------------------------------------------------------------------------------

def render_trace(records: list[dict]) -> str:
    """The records of one question as a plain table."""
    if not records:
        return "No question has been asked yet."
    rows = [("step", "type", "detail", "tok_in", "tok_out", "cost_usd", "ms")]
    for r in records:
        detail = r.get("tool") or r.get("verdict") or r.get("behavior") or r.get("op") or ""
        if r["type"] == "guardrail":
            detail = str(r.get("cls", ""))
        elif r["type"] == "plan":
            detail = str(r.get("query_type", ""))
        elif r["type"] == "gate":
            detail = str(r.get("status", ""))
        rows.append((str(r.get("step", 0)), r["type"], str(detail)[:40], str(r.get("tokens_in", 0)),
                     str(r.get("tokens_out", 0)), f"{r.get('cost_usd', 0.0):.6f}", str(r.get("latency_ms", 0))))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip() for row in rows)


def _trace_of(agent: Agent, reply: Reply | None) -> list[dict]:
    if reply is None:
        return []
    return [r for r in agent.tracer.records if r.get("trace_id") == reply.trace_id]


MEMORY_DISABLED = "Persistent memory is disabled (memory_backend: none); preferences last for this session only."


def _view_memory(rt: Runtime, out: TextIO, err: TextIO) -> bool:
    if rt.memory is None:
        print(MEMORY_DISABLED, file=out)
        return True
    try:
        view = rt.agent.view_memory()
    except MemoryStoreError as e:
        print(f"error: cannot read memory: {e}", file=err)
        return False
    finally:
        rt.notice_once()
    print(json.dumps(view, indent=2, sort_keys=True), file=out)
    return True


def _wipe_memory(rt: Runtime, session: Session, out: TextIO, err: TextIO) -> bool:
    if rt.memory is None:
        print(MEMORY_DISABLED, file=out)
        return True
    try:
        result = rt.agent.wipe_memory(session)
    except MemoryStoreError as e:
        print(f"error: cannot wipe memory: {e}", file=err)
        return False
    finally:
        rt.notice_once()
    if not result.verified_empty:
        print("error: the wipe could not be verified, memory may not be empty", file=err)
        return False
    print("Memory wiped (verified empty).", file=out)
    return True


def _ask(rt: Runtime, session: Session, text: str, out: TextIO, err: TextIO) -> Reply | None:
    if len(text) > MAX_MESSAGE_CHARS:
        print(f"error: message is longer than {MAX_MESSAGE_CHARS} characters", file=err)
        return None
    reply = rt.agent.ask(session, text)
    rt.notice_once(session)
    print(reply.text, file=out, flush=True)      # flushed: a harness reading a pipe sees each reply at once
    return reply


# -- commands ------------------------------------------------------------------------------------------------------------

def run_chat(rt: Runtime, stdin: TextIO, out: TextIO, err: TextIO) -> int:
    session = Session(session_id=_new_session_id())
    interactive = stdin.isatty()
    last: Reply | None = None
    print("Poker study assistant. " + HELP, file=out, flush=True)
    code = EXIT_OK
    try:
        while True:
            if interactive:
                print("you> ", end="", file=out)
            out.flush()                         # everything printed so far is visible before blocking on input
            line = stdin.readline()
            if line == "":                      # EOF
                break
            text = line.strip()
            if not text:
                continue
            if text.startswith("/"):
                cmd = text.split()[0].lower()
                if cmd == "/quit":
                    break
                elif cmd == "/memory":
                    _view_memory(rt, out, err)
                elif cmd == "/trace":
                    print(render_trace(_trace_of(rt.agent, last)), file=out)
                elif cmd == "/wipe" and rt.memory is None:       # nothing to erase: no confirmation question
                    _wipe_memory(rt, session, out, err)
                elif cmd == "/wipe":
                    print("Erase all saved memory? Type y to confirm: ", end="", file=out, flush=True)
                    answer = stdin.readline().strip().lower()
                    if answer == "y":
                        _wipe_memory(rt, session, out, err)
                    else:
                        print("Wipe cancelled.", file=out)
                else:
                    print(f"Unknown command {cmd}. {HELP}", file=out)
                continue
            reply = _ask(rt, session, text, out, err)
            last = reply or last
    except KeyboardInterrupt:
        print("", file=out)
        code = EXIT_INTERRUPT
    finally:
        rt.finish(session)
    return code


def run_ask(rt: Runtime, question: str, out: TextIO, err: TextIO) -> int:
    session = Session(session_id=_new_session_id())
    try:
        reply = _ask(rt, session, question, out, err)
    finally:
        rt.finish(session)
    return EXIT_FAIL if reply is None else EXIT_OK


def run_wipe(rt: Runtime, yes: bool, stdin: TextIO, out: TextIO, err: TextIO) -> int:
    if not yes and rt.memory is not None:
        print("Erase all saved memory? Type y to confirm: ", end="", file=out, flush=True)
        if stdin.readline().strip().lower() != "y":
            print("Wipe cancelled.", file=out)
            return EXIT_OK
    return EXIT_OK if _wipe_memory(rt, Session(session_id=_new_session_id()), out, err) else EXIT_FAIL


# -- entry ---------------------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None, *, env: Mapping[str, str] | None = None, stdin: TextIO | None = None,
         stdout: TextIO | None = None, stderr: TextIO | None = None, cfg: Config | None = None, llm=None,
         secrets_file: Path | None = DEFAULT_SECRETS_FILE) -> int:
    """Run one CLI command and return its exit code. `env` defaults to the process environment (read-only: nothing is
    ever written to it); `cfg` and `llm` can be injected by tests."""
    stdin, out, err = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    argv = list(sys.argv[1:] if argv is None else argv)
    debug = "--debug" in argv
    rt: Runtime | None = None
    try:
        words = [a for a in argv if a != "--debug"]
        if words[:1] == ["eval"]:                # the harness owns its arguments and its own exit codes
            from .evalkit.harness import main as eval_main
            return eval_main(words[1:], env=env, out=out, cfg=cfg, llm=llm, secrets_file=secrets_file)
        args = build_parser().parse_args(argv)
        cfg = cfg or load_config(env)
        if args.command == "serve":              # the API builds its own agent and memory store and tolerates a missing key
            from .api import serve
            return serve(cfg, err, out, env=env, llm=llm, secrets_file=secrets_file, host=args.host, port=args.port)
        rt = Runtime.start(cfg, err, env, llm=llm, secrets_file=secrets_file)
        if args.command == "chat":
            return run_chat(rt, stdin, out, err)
        if args.command == "ask":
            return run_ask(rt, args.question, out, err)
        if args.command == "memory":
            return EXIT_OK if _view_memory(rt, out, err) else EXIT_FAIL
        return run_wipe(rt, args.yes, stdin, out, err)
    except SystemExit as e:                      # `--help`
        return e.code if isinstance(e.code, int) else EXIT_OK
    except CliUsageError as e:
        print(f"usage error: {e}", file=err)
        return EXIT_USAGE
    except (ConfigError, NoApiKeyError) as e:
        print(f"error: {e}", file=err)
        return EXIT_USAGE
    except KeyboardInterrupt:
        return EXIT_INTERRUPT
    except Exception as e:  # noqa: BLE001 - FR-35: one readable line, no traceback unless --debug
        if debug:
            raise
        print(f"error: unexpected failure ({type(e).__name__}); run again with --debug for details", file=err)
        return EXIT_FAIL
    finally:
        if rt is not None:
            rt.close()
