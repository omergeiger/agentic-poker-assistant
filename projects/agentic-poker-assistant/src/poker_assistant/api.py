"""HTTP API (DESIGN 4.10, ADR-5, ADR-18, FR-34): stdlib `ThreadingHTTPServer`, one `Service` per process.

Routes: `GET /health`, `POST /chat`, `GET /memory`, `DELETE /memory`, `POST /session/end`, and (hosted only) `GET /` (web page, H6) and `POST /session`. The `Service` owns the one agent,
the one memory store (`open_memory` called exactly once, `close()` on shutdown), the session table and the lock that
serializes every agent and store call (single local user, one MCP connection). The guardrail and the output gate run inside
`Agent.ask`, so a reply over HTTP is the same text the CLI prints. No stack trace and no key material ever leaves the process.

Live mode without a key still starts: `/health` reports `llm: no_key` and `/chat` answers 503 with the clear message.
"""
from __future__ import annotations

import contextlib
import json
import secrets
import signal
import sys
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Mapping, TextIO

from . import __version__
from .agent import Agent, build_agent
from .config import Config
from .identity import verified_email
from .jwt_verify import JwtVerifier
from .limits import DailyBudget, SlidingWindow
from .llm import MockPolicyLLM
from .memory import MemoryStore, MemoryStoreError, open_memory, tracer_sink
from .secrets import DEFAULT_SECRETS_FILE, NO_KEY_MESSAGE, NoApiKeyError, load_api_key
from .session import Session
from . import web
from .table_spec import TABLE_ORDER
from .trace import Tracer

MAX_MESSAGE_CHARS = 4000
MAX_BODY_BYTES = 64 * 1024
MAX_SESSION_ID_CHARS = 100
MAX_SESSIONS = 50
MCP_DEGRADED_NOTICE = "Note: memory server unavailable, using the local memory file."
SESSION_ONLY_NOTICE = "Note: persistent memory is unavailable, this session's memory will not be saved."

HOSTED_NOTICE = ("Notice: your questions and the assistant's answers, together with your Google account email, are logged for 30 days "
                 "for operation and cost control, then deleted. Do not enter personal data or details of a live real-money hand. "
                 "The assistant does not remember you between sessions.")
BUSY_RETRY_S = 5
FULL_RETRY_S = 30

Response = tuple[int, dict]
UNAUTHENTICATED: Response = (401, {"error": {"code": "unauthenticated", "message": "authentication required"}})   # one body for every cause
SESSION_NOT_FOUND: Response = (404, {"error": {"code": "session_not_found", "message": "no such session; start one with POST /session"}})


def error_body(code: str, message: str, **extra) -> dict:
    return {"error": {"code": code, "message": message, **extra}}


class Service:
    """All API behavior without any socket code, so handler tests and unit tests share it."""

    def __init__(self, cfg: Config, llm=None, env: Mapping[str, str] | None = None,
                 secrets_file: Path | None = DEFAULT_SECRETS_FILE, err: TextIO | None = None,
                 clock: Callable[[], float] = time.monotonic, verifier: JwtVerifier | None = None,
                 wall_clock: Callable[[], float] = time.time):
        self.cfg, self._err, self._clock = cfg, err or sys.stderr, clock
        self.verifier = (verifier or JwtVerifier(cfg.iap_audience)) if cfg.hosted else None   # hosted: identity is mandatory
        self.lock = threading.RLock()
        self.window = SlidingWindow(cfg.rate_per_min, clock=clock) if cfg.hosted else None      # DESIGN_HOSTED 6: per minute, whole service
        self.budget = DailyBudget(cfg.global_daily_cost_usd, clock=wall_clock) if cfg.hosted else None   # UTC day, soft (RAM only)
        self.sessions: dict[str, Session] = {}
        self._touched: dict[str, float] = {}
        self._said: set[str] = set()
        self._closed = False
        self.agent: Agent | None = None
        if llm is None and cfg.llm_mode == "mock":
            llm = MockPolicyLLM()
        if llm is not None:
            self.llm_status = "mock" if cfg.llm_mode == "mock" else "live"
        elif load_api_key(env, secrets_file) is None:
            self.llm_status = "no_key"
        else:
            self.llm_status = "live"
        if self.llm_status != "no_key":
            self.agent = build_agent(cfg, llm=llm, env=env, secrets_file=secrets_file)
        tracer = self.tracer = self.agent.tracer if self.agent else Tracer(cfg.trace_dir, sink=cfg.trace_sink)
        self.memory: MemoryStore | None = open_memory(cfg, tracer_sink(tracer))      # exactly once per process
        if self.agent:
            self.agent.memory = self.memory

    # -- helpers ------------------------------------------------------------------------------------------------------

    def _notice(self) -> None:
        if self.memory is not None and self.memory.memory_degraded and "mcp" not in self._said:
            self._said.add("mcp")
            print(MCP_DEGRADED_NOTICE, file=self._err, flush=True)

    def _tables_status(self) -> str:
        missing = [n for n in TABLE_ORDER if not (Path(self.cfg.tables_dir) / f"{n}.csv").is_file()]
        return "ok" if not missing else "missing"

    def _expire(self) -> None:
        """Flush and drop sessions idle past `session_ttl_s` (caller holds the lock)."""
        now = self._clock()
        for sid in [s for s, t in self._touched.items() if now - t > self.cfg.session_ttl_s]:
            self._drop(sid)

    @contextlib.contextmanager
    def _as(self, user: str | None):
        """Traces written inside the block (caller holds the lock) carry `user`; hosted only, never leaks to the next caller."""
        previous, self.tracer.user = self.tracer.user, user
        try:
            yield
        finally:
            self.tracer.user = previous

    def _drop(self, sid: str) -> None:
        session = self.sessions.pop(sid, None)
        self._touched.pop(sid, None)
        if session is not None and self.agent is not None:
            with self._as(session.owner):                              # a flush of another user's session is traced as theirs
                self.agent.end_session(session)

    def _owned(self, sid: str, user: str | None) -> Session | None:
        """Hosted: the live session `sid` if `user` owns it, else None (missing, expired and foreign look the same). Caller holds the lock."""
        self._expire()
        session = self.sessions.get(sid)
        if session is None or session.owner != user:
            return None
        self._touched[sid] = self._clock()
        return session

    def _session(self, sid: str) -> Session:
        self._expire()
        session = self.sessions.get(sid)
        if session is None:
            while len(self.sessions) >= MAX_SESSIONS:                  # oldest (least recently used) is flushed, then evicted
                self._drop(min(self._touched, key=self._touched.get))
            session = self.sessions[sid] = Session(session_id=sid)
        self._touched[sid] = self._clock()
        return session

    # -- routes -------------------------------------------------------------------------------------------------------

    def authenticate(self, headers) -> str | None:
        """Hosted: the verified caller email, or None (the handler answers 401). Local mode: always None, headers ignored."""
        if self.verifier is None:
            return None
        def mismatch(email: str) -> None:                             # `user` passed explicitly: no lock, no shared state
            self.tracer.record("-", "auth-" + uuid.uuid4().hex[:12], "identity_mismatch", user=email)
        return verified_email(headers, self.verifier, mismatch)

    def _limited(self, user: str | None) -> Response | None:
        """Hosted per-minute window shared by POST /chat and POST /session (429 `rate_limited`), else None."""
        retry = self.window.admit() if self.window is not None else None
        if retry is None:
            return None
        self.tracer.record("-", "lim-" + uuid.uuid4().hex[:12], "limit", user=user, limit="rate_limited")
        return 429, error_body("rate_limited", "too many requests, try again shortly", retry_after=retry)

    def _busy(self, user: str | None) -> Response:
        self.tracer.record("-", "lim-" + uuid.uuid4().hex[:12], "limit", user=user, limit="busy")
        return 429, error_body("busy", "another question is running, try again in a few seconds", retry_after=BUSY_RETRY_S)

    def _over_budget(self, user: str | None) -> Response | None:
        """Hosted daily cost budget (503 `service_budget_exceeded`, `Retry-After` to the next UTC midnight), else None."""
        retry = self.budget.admit() if self.budget is not None else None
        if retry is None:
            return None
        self.tracer.record("-", "lim-" + uuid.uuid4().hex[:12], "limit", user=user, limit="service_budget_exceeded")
        return 503, error_body("service_budget_exceeded", "the daily service budget is used up, try again after midnight UTC",
                               retry_after=retry)

    def create_session(self, user: str | None) -> Response:
        """Hosted `POST /session`: a server-issued 128-bit id bound to the caller; never evicts anyone (a full table is a 503)."""
        if not self.cfg.hosted or user is None:
            return UNAUTHENTICATED
        limited = self._limited(user)
        if limited:
            return limited
        if not self.lock.acquire(blocking=False):                     # never hang behind a running question
            return self._busy(user)
        try:
            self._expire()
            if len(self.sessions) >= MAX_SESSIONS:
                return 503, error_body("busy", "the service has no free session, try again later", retry_after=FULL_RETRY_S)
            sid = secrets.token_urlsafe(16)
            self.sessions[sid] = Session(session_id=sid, owner=user)
            self._touched[sid] = self._clock()
        finally:
            self.lock.release()
        return 201, {"session_id": sid, "notice": HOSTED_NOTICE}

    def health(self) -> Response:
        if self.cfg.hosted:                                           # lock-free: a probe never waits behind a running question
            return 200, {"status": "ok" if self._tables_status() == "ok" else "degraded"}      # status only, nothing about the deployment
        with self.lock:
            tables = self._tables_status()
            mcp = self.memory.mcp_status() if self.memory is not None else "off"
        return 200, {"status": "ok" if tables == "ok" else "degraded", "model": self.cfg.model, "mcp": mcp,
                     "tables": tables, "version": __version__, "llm": self.llm_status}

    def chat(self, body: object, user: str | None = None) -> Response:
        if self.cfg.hosted and user is None:                          # defence in depth: never serve a caller without identity
            return UNAUTHENTICATED
        if not isinstance(body, dict):
            return 400, error_body("bad_request", "body must be a JSON object with session_id and message")
        sid, message = body.get("session_id"), body.get("message")
        if not isinstance(sid, str) or not sid.strip() or len(sid) > MAX_SESSION_ID_CHARS:
            return 400, error_body("bad_request", f"session_id must be a non-empty string of at most {MAX_SESSION_ID_CHARS} characters")
        if not isinstance(message, str) or not message.strip():
            return 400, error_body("bad_request", "message must be a non-empty string")
        if len(message) > MAX_MESSAGE_CHARS:
            return 400, error_body("bad_request", f"message is longer than {MAX_MESSAGE_CHARS} characters")
        if self.agent is None:
            return 503, error_body("no_api_key", NO_KEY_MESSAGE)
        if self.cfg.hosted:
            limited = self._limited(user)
            if limited:
                return limited
            over = self._over_budget(user)
            if over:
                return over
            if not self.lock.acquire(blocking=False):                 # one question at a time: never wait
                return self._busy(user)
        else:
            self.lock.acquire()
        try:
            with self._as(user):                                      # one caller at a time under the lock: traces carry `user`
                if self.cfg.hosted:
                    session = self._owned(sid, user)                  # never created implicitly; foreign == missing
                    if session is None:
                        return SESSION_NOT_FOUND
                else:
                    session = self._session(sid)
                try:
                    reply = self.agent.ask(session, message)
                except Exception as e:  # noqa: BLE001 - FR-35: generic message plus a trace id, never a stack trace
                    trace_id = "e-" + uuid.uuid4().hex[:12]
                    self.agent.tracer.record(sid, trace_id, "error", error=type(e).__name__)
                    return 500, error_body("internal_error", "unexpected error, see the trace", trace_id=trace_id)
                if self.budget is not None:
                    self.budget.add(reply.cost_usd)                   # actual cost of the answer, counted against the UTC day
                self._notice()
        finally:
            self.lock.release()
        return 200, {"reply": reply.text, "trace_id": reply.trace_id, "behavior": reply.behavior, "degraded": reply.degraded}

    def get_memory(self, user: str | None = None) -> Response:
        if self.memory is None:
            return 200, {"memory": "disabled"}
        with self.lock, self._as(user):
            try:
                view = self.memory.view()
            except MemoryStoreError as e:
                return 503, error_body("memory_unavailable", f"cannot read memory: {e}")
            finally:
                self._notice()
        return 200, view

    def wipe_memory(self, user: str | None = None) -> Response:
        if self.memory is None:                                       # nothing is persisted, so nothing to erase
            return 200, {"wiped": True}
        with self.lock, self._as(user):
            try:
                result = self.memory.wipe()
            except MemoryStoreError as e:
                return 503, error_body("memory_unavailable", f"cannot wipe memory: {e}")
            finally:
                self._notice()
            if not result.verified_empty:
                return 500, error_body("wipe_unverified", "the wipe could not be verified, memory may not be empty")
            for s in self.sessions.values():                          # nothing may write the wiped data back at session end
                if self.cfg.hosted and s.owner != user:                # hosted: only the caller's own sessions are touched
                    continue
                s.preferences.clear()
                s.topics.clear()
                s.dirty_prefs.clear()
                s.hand_state.clear()
        return 200, {"wiped": True}

    def end_session(self, body: object, user: str | None = None) -> Response:
        sid = body.get("session_id") if isinstance(body, dict) else None
        if not isinstance(sid, str) or not sid.strip():
            return 400, error_body("bad_request", "session_id must be a non-empty string")
        if self.cfg.hosted:
            if not self.lock.acquire(blocking=False):                 # never hang behind a running question
                return self._busy(user)
            try:
                with self._as(user):
                    if self._owned(sid, user) is None:
                        return SESSION_NOT_FOUND                       # same answer as for an id that never existed
                    self._drop(sid)
                    self._notice()
                    return 200, {"ended": True, "session_id": sid}
            finally:
                self.lock.release()
        with self.lock, self._as(user):
            known = sid in self.sessions
            self._drop(sid)
            self._notice()
        return 200, {"ended": known, "session_id": sid}

    def close(self) -> None:
        """Flush every open session, then stop the memory server (idempotent)."""
        with self.lock:
            if self._closed:
                return
            self._closed = True
            try:
                for sid in list(self.sessions):
                    self._drop(sid)
            finally:
                if self.memory is not None:
                    self.memory.close()


class Handler(BaseHTTPRequestHandler):
    service: Service
    server_version = "poker-assistant"
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args) -> None:       # request line only (no body, no headers); stderr
        print(f"{self.address_string()} {fmt % args}", file=self.service._err, flush=True)

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        retry = body.get("error", {}).get("retry_after") if status in (429, 503) and isinstance(body.get("error"), dict) else None
        if retry is not None:
            self.send_header("Retry-After", str(retry))
        self.end_headers()
        self.wfile.write(data)

    def _send_page(self) -> None:
        """Hosted `GET /`: the chat page (DESIGN_HOSTED 12.1). Identity is checked like every other route, so a request without
        a valid IAP assertion gets the one 401 body, not the page."""
        if self.service.authenticate(self.headers) is None:
            return self._send(*UNAUTHENTICATED)
        nonce = web.new_nonce()
        data = web.render_page(HOSTED_NOTICE, nonce)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", web.csp(nonce))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _csrf_ok(self) -> bool:
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        return ctype == "application/json" and self.headers.get("X-PSA-Client") == "web"

    def _read_json(self) -> tuple[object, Response | None]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length <= 0 or length > MAX_BODY_BYTES:
            return None, (400, error_body("bad_request", "a JSON body of at most 64 KB is required"))
        try:
            return json.loads(self.rfile.read(length).decode("utf-8")), None
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, (400, error_body("bad_request", "invalid JSON"))

    def _route(self, method: str) -> Response:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        user = None
        if self.service.cfg.hosted and not (method == "GET" and path == "/health"):
            if method == "POST" and not self._csrf_ok():                      # DESIGN_HOSTED 5.4, before identity (step 1)
                return 400, error_body("bad_request", "POST needs Content-Type application/json and X-PSA-Client: web")
            user = self.service.authenticate(self.headers)
            if user is None:
                return UNAUTHENTICATED
        table = {("GET", "/health"): self.service.health, ("GET", "/memory"): lambda: self.service.get_memory(user),
                 ("DELETE", "/memory"): lambda: self.service.wipe_memory(user)}
        if (method, path) in table:
            return table[(method, path)]()
        if method == "POST" and path == "/session" and self.service.cfg.hosted:
            return self.service.create_session(user)
        if (method, path) in (("POST", "/chat"), ("POST", "/session/end")):
            body, bad = self._read_json()
            if bad:
                return bad
            return self.service.chat(body, user) if path == "/chat" else self.service.end_session(body, user)
        if path in ("/health", "/chat", "/memory", "/session/end") or (path == "/session" and self.service.cfg.hosted):
            return 405, error_body("method_not_allowed", f"{method} is not allowed on {path}")
        return 404, error_body("not_found", f"no such route: {path}")

    def _handle(self, method: str) -> None:
        try:
            if method == "GET" and self.service.cfg.hosted and self.path.split("?", 1)[0] == "/":
                return self._send_page()
            status, body = self._route(method)
        except Exception:  # noqa: BLE001 - last resort: generic message, no stack trace
            status, body = 500, error_body("internal_error", "unexpected error", trace_id="e-" + uuid.uuid4().hex[:12])
        self._send(status, body)

    def do_GET(self) -> None: self._handle("GET")          # noqa: E704
    def do_POST(self) -> None: self._handle("POST")        # noqa: E704
    def do_DELETE(self) -> None: self._handle("DELETE")    # noqa: E704
    def do_PUT(self) -> None: self._handle("PUT")          # noqa: E704


def make_server(service: Service, host: str | None = None, port: int | None = None) -> ThreadingHTTPServer:
    """Bind (port 0 picks a free port) without serving; the caller runs `serve_forever` and `shutdown`."""
    handler = type("BoundHandler", (Handler,), {"service": service})
    server = ThreadingHTTPServer((host or service.cfg.host, service.cfg.port if port is None else port), handler)
    server.daemon_threads = True
    return server


class _Terminated(Exception):
    """SIGTERM turned into an exception of the main thread so shutdown runs the normal cleanup."""


def serve(cfg: Config, err: TextIO, out: TextIO, env: Mapping[str, str] | None = None, llm=None,
          secrets_file: Path | None = DEFAULT_SECRETS_FILE, host: str | None = None, port: int | None = None) -> int:
    """Run the server in the foreground until Ctrl-C or SIGTERM; flush sessions and close the memory store on every exit.
    Returns 0 after SIGTERM, 130 after Ctrl-C, 1 when the address cannot be bound."""
    service = Service(cfg, llm=llm, env=env, secrets_file=secrets_file, err=err)
    previous = None
    try:
        try:
            server = make_server(service, host, port)
        except OSError as e:
            print(f"error: cannot listen on {host or cfg.host}:{cfg.port if port is None else port}: {e.strerror or e}", file=err)
            return 1
        if threading.current_thread() is threading.main_thread():
            def on_term(signum, frame):
                raise _Terminated()
            previous = signal.signal(signal.SIGTERM, on_term)
        bound_host, bound_port = server.server_address[:2]
        print(f"Serving on http://{bound_host}:{bound_port} (llm: {service.llm_status}). Ctrl-C to stop.", file=out, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 130
        except _Terminated:
            return 0
        finally:
            server.server_close()
        return 0
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
        service.close()
