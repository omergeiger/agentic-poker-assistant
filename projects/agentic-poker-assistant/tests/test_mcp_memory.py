"""MCP client and MCP-backed memory store (DESIGN 4.3, ADR-17; AC-18, AC-19). Every test starts its own server process
(the Python fake, or the pinned Node server in the one `needs_node` test) and stops it before returning (D6)."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from poker_assistant.config import ConfigError, load_config
from poker_assistant.mcp_client import REQUIRED_TOOLS, MCPClient, MCPError, MCPTimeout
from poker_assistant.memory import (FallbackGraphStore, FileGraphStore, McpGraphStore, MemoryStore, MemoryUnavailable,
                                    open_memory, tracer_sink)
from poker_assistant.trace import Tracer

ROOT = Path(__file__).resolve().parent.parent
FAKE = ROOT / "tests" / "fixtures" / "fake_memory_server.py"
REAL_SERVER = ROOT / "mcp" / "node_modules" / "@modelcontextprotocol" / "server-memory" / "dist" / "index.js"
DAY = lambda: "2026-12-06"  # noqa: E731


class Rig:
    """One fake-server setup: file paths, an event list, and every client/store created (all closed at teardown)."""

    def __init__(self, tmp_path: Path, mode: str = "ok"):
        self.dir, self.mode = tmp_path, mode
        self.file = tmp_path / "memory.jsonl"
        self.connects, self.calls = tmp_path / "connects.log", tmp_path / "calls.log"
        self.events: list[tuple[str, dict]] = []
        self.clients: list[MCPClient] = []

    def sink(self, event, **fields):
        self.events.append((event, fields))

    def client(self, call_timeout_s=5.0, command=sys.executable, args=None, **kw) -> MCPClient:
        env = {"FAKE_MEMORY_FILE": str(self.file), "FAKE_CONNECT_LOG": str(self.connects),
               "FAKE_CALL_LOG": str(self.calls), "FAKE_MODE": self.mode}
        c = MCPClient(command, [str(FAKE)] if args is None else args, env=env, cwd=ROOT, call_timeout_s=call_timeout_s,
                      on_event=self.sink, **kw)
        self.clients.append(c)
        return c

    def store(self, **kw) -> MemoryStore:
        return MemoryStore(FallbackGraphStore(McpGraphStore(self.client(**kw)), FileGraphStore(self.file), self.sink),
                           3, DAY)

    def pids(self) -> list[int]:
        return [int(x) for x in self.connects.read_text().split()] if self.connects.exists() else []

    def names(self, event):
        return [f for e, f in self.events if e == event]


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def gone(pid: int, wait=5.0) -> bool:
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    for c in r.clients:
        c.close()
    for pid in r.pids():
        assert gone(pid), f"server process {pid} left running"


# -- connect ---------------------------------------------------------------------------------------------------------

def test_connect_lists_tools_and_emits_mcp_connect(rig):
    c = rig.client()
    tools = c.connect()
    assert set(REQUIRED_TOOLS) <= set(tools) and c.connected
    (ev,) = rig.names("mcp_connect")
    assert set(ev["tools"]) == set(tools)
    assert len(rig.pids()) == 1 and c.connections == 1


def test_connect_twice_keeps_one_connection(rig):
    c = rig.client()
    c.connect()
    c.connect()
    assert len(rig.pids()) == 1 and c.connections == 1


def test_connect_fails_for_a_nonexistent_command(rig):
    c = rig.client(command=str(rig.dir / "no-such-binary"), args=[])
    with pytest.raises(MCPError):
        c.connect()
    assert not c.connected


def test_connect_fails_when_the_server_exits_at_once(rig):
    c = rig.client(args=["-c", "import sys; sys.exit(2)"])
    with pytest.raises(MCPError):
        c.connect()


def test_connect_times_out_when_the_server_never_answers(rig):
    c = rig.client(args=["-c", "import time; time.sleep(30)"], connect_timeout_s=0.5)
    started = time.monotonic()
    with pytest.raises(MCPTimeout):
        c.connect()
    assert time.monotonic() - started < 10


def test_connect_refuses_a_server_without_the_required_tools(tmp_path):
    r = Rig(tmp_path, "drop_tools")
    c = r.client()
    try:
        with pytest.raises(MCPError, match="lacks required tools: create_entities"):
            c.connect()
        assert not c.connected
    finally:
        c.close()
    assert all(gone(p) for p in r.pids())


def test_a_lost_connection_is_not_reopened(rig):
    c = rig.client()
    c.connect()
    c.close()
    with pytest.raises(MCPError):
        c.connect()
    assert len(rig.pids()) == 1


# -- read and write --------------------------------------------------------------------------------------------------

def test_write_read_round_trip_through_the_server(rig):
    m = rig.store()
    m.save_preference("stakes", "NL50")
    assert m.load_preferences() == {"stakes": "NL50"}
    assert not m.memory_degraded
    lines = [json.loads(ln) for ln in rig.file.read_text().splitlines()]
    assert lines == [{"type": "entity", "name": "learner", "entityType": "learner_profile",
                      "observations": ["pref:stakes=NL50"]}]
    m.close()


def test_a_second_process_sees_what_the_first_wrote(rig, tmp_path):
    first = rig.store()
    first.save_preference("game", "6-max NL25")
    first.log_topics(["pot_odds"])
    first.log_hand({"position": "BTN", "hero_cards": "AsKh", "action": "open"})
    first.close()
    second = Rig(tmp_path / "again", "ok")
    second.dir.mkdir()
    second.file = rig.file
    s = second.store()
    try:
        assert s.view() == {"preferences": {"game": "6-max NL25"}, "study_log": [{"topic": "pot_odds", "date": "2026-12-06"}],
                            "recent_hands": ["BTN AKo open"]}
    finally:
        s.close()
    assert all(gone(p) for p in second.pids())


def test_every_graph_operation_goes_through_its_mcp_tool(rig):
    m = rig.store()
    m.save_preference("game", "x")        # read_graph, create_entities, add_observations
    m.save_preference("game", "y")        # + delete_observations
    m.wipe()                              # delete_entities, read_graph
    m.close()
    assert {"read_graph", "create_entities", "add_observations", "delete_observations", "delete_entities"} \
        <= set(rig.calls.read_text().split())
    assert not rig.names("mcp_degraded")


def test_mcp_calls_land_in_the_trace(rig, tmp_path):
    tracer = Tracer()
    sink = tracer_sink(tracer)
    c = MCPClient(sys.executable, [str(FAKE)], env={"FAKE_MEMORY_FILE": str(rig.file), "FAKE_CONNECT_LOG": str(rig.connects)},
                  cwd=ROOT, on_event=sink)
    rig.clients.append(c)
    m = MemoryStore(FallbackGraphStore(McpGraphStore(c), FileGraphStore(rig.file), sink), 3, DAY)
    m.load_preferences()
    kinds = [r["type"] for r in tracer.records]
    assert kinds[0] == "mcp_connect" and "mcp_call" in kinds
    call = next(r for r in tracer.records if r["type"] == "mcp_call")
    assert call["tool"] == "read_graph" and call["ok"] is True and call["session"] == "memory"
    assert set(REQUIRED_TOOLS) <= set(tracer.records[0]["tools"])


def test_wipe_is_verified_empty_through_the_server(rig):
    m = rig.store()
    m.save_preference("game", "x")
    m.log_topics(["a"])
    res = m.wipe()
    assert res.verified_empty and res.entities_removed == 2
    assert rig.file.read_text() == ""
    m.close()


def test_a_tool_error_surfaces_as_memory_unavailable(rig):
    store = McpGraphStore(rig.client())
    with pytest.raises(MemoryUnavailable, match="reported an error"):
        store.add_observations([{"entityName": "ghost", "contents": ["x"]}])
    store.close()


def test_calling_before_connect_or_after_close_raises(rig):
    c = rig.client()
    with pytest.raises(MCPError, match="not open"):
        c.call("read_graph")
    c.connect()
    assert c.call("read_graph") == {"entities": [], "relations": []}
    c.close()
    with pytest.raises(MCPError, match="not open"):
        c.call("read_graph")


def test_context_manager_connects_and_closes(rig):
    with rig.client() as c:
        assert c.connected
        (pid,) = rig.pids()
    assert not c.connected and gone(pid)


def test_a_broken_event_sink_does_not_break_calls(rig):
    def bad(event, **fields):
        raise RuntimeError("sink down")
    c = rig.client()
    c._sink = bad
    c.connect()
    assert c.call("read_graph")["entities"] == []


# -- failure, degraded, timeout --------------------------------------------------------------------------------------

def test_nonexistent_command_degrades_to_the_file_and_still_works(rig):
    m = MemoryStore(FallbackGraphStore(McpGraphStore(rig.client(command=str(rig.dir / "nope"), args=[])),
                                       FileGraphStore(rig.file), rig.sink), 3, DAY)
    assert not m.memory_degraded                           # nothing has been tried yet
    m.save_preference("experience", "intermediate")
    assert m.memory_degraded and "connect failed" in m.degraded_reason
    assert m.load_preferences() == {"experience": "intermediate"}
    assert "experience" in rig.file.read_text()            # persisted by the JSONL fallback
    (ev,) = rig.names("mcp_degraded")                      # reported once, not per operation
    assert ev["fallback"] == "jsonl"


def test_server_killed_mid_session_degrades_and_the_operation_is_repeated(tmp_path):
    r = Rig(tmp_path, "ok")
    m = r.store()
    try:
        m.save_preference("game", "NL25")
        (pid,) = r.pids()
        os.kill(pid, 9)
        assert gone(pid)
        m.save_preference("stakes", "NL50")                # the call finds a dead server and falls back
        assert m.memory_degraded
        assert m.load_preferences() == {"game": "NL25", "stakes": "NL50"}
        assert len(r.names("mcp_degraded")) == 1
    finally:
        m.close()


def test_server_dying_during_a_call_degrades(tmp_path):
    r = Rig(tmp_path, "die")
    m = r.store()
    try:
        assert m.load_preferences() == {}                  # answered by the fallback after the server exited
        assert m.memory_degraded
    finally:
        m.close()
    assert all(gone(p) for p in r.pids())


def test_call_timeout_raises_and_degrades(tmp_path):
    r = Rig(tmp_path, "slow")
    c = r.client(call_timeout_s=0.3)
    started = time.monotonic()
    try:
        c.connect()
        with pytest.raises(MCPTimeout, match="timed out"):
            c.call("read_graph")
        assert time.monotonic() - started < 4
        (ev,) = [f for e, f in r.events if e == "mcp_call"]
        assert ev["ok"] is False
    finally:
        c.close()
    assert all(gone(p) for p in r.pids())


def test_timeout_in_the_store_degrades_to_the_file(tmp_path):
    r = Rig(tmp_path, "slow")
    r.file.write_text(json.dumps({"type": "entity", "name": "learner", "entityType": "learner_profile",
                                  "observations": ["pref:game=NL10"]}) + "\n")
    m = r.store(call_timeout_s=0.3)
    try:
        assert m.load_preferences() == {"game": "NL10"}    # read from the JSONL after the MCP read timed out
        assert m.memory_degraded and "timed out" in m.degraded_reason
    finally:
        m.close()
    assert all(gone(p) for p in r.pids())


def test_degraded_store_stays_on_the_file_and_never_reconnects(tmp_path):
    r = Rig(tmp_path, "die")
    m = r.store()
    try:
        m.load_preferences()
        m.save_preference("game", "x")
        m.log_topics(["t"])
        assert len(r.pids()) == 1 and m.memory_degraded
    finally:
        m.close()


def test_primary_that_raises_something_else_is_not_swallowed(tmp_path):
    class Rejecting:
        def read_graph(self):
            raise ValueError("bug")
    f = FallbackGraphStore(Rejecting(), FileGraphStore(tmp_path / "m.jsonl"))
    with pytest.raises(ValueError):
        f.read_graph()
    assert not f.memory_degraded


def test_fallback_reports_degraded_and_survives_a_failing_close_or_sink(tmp_path):
    class Down:
        def read_graph(self):
            raise MemoryUnavailable("down")

        def close(self):
            raise RuntimeError("close failed")

    def bad_sink(event, **fields):
        raise RuntimeError("sink failed")
    f = FallbackGraphStore(Down(), FileGraphStore(tmp_path / "m.jsonl"), bad_sink)
    assert f.read_graph()["entities"] == []
    assert f.memory_degraded and f.degraded_reason == "down"


def test_malformed_read_graph_answer_is_unavailable(tmp_path):
    class Odd:
        connected = True

        def call(self, tool, arguments=None):
            return {"entities": [{"no_name": 1}]} if arguments is None else []

        def close(self):
            pass
    with pytest.raises(MemoryUnavailable, match="unexpected shape"):
        McpGraphStore(Odd()).read_graph()
    class NotDict(Odd):
        def call(self, tool, arguments=None):
            return []
    with pytest.raises(MemoryUnavailable, match="unexpected shape"):
        McpGraphStore(NotDict()).read_graph()


# -- shutdown --------------------------------------------------------------------------------------------------------

def test_close_stops_the_server_process_and_is_idempotent(rig):
    c = rig.client()
    c.connect()
    (pid,) = rig.pids()
    assert alive(pid)
    c.close()
    assert gone(pid) and not c.connected
    c.close()                                             # a second close is a no-op
    c.close()


def test_close_without_connect_is_fine(rig):
    rig.client().close()
    assert rig.pids() == []


def test_memory_store_close_stops_the_server_and_file_store_close_is_a_noop(rig, tmp_path):
    m = rig.store()
    m.load_preferences()
    (pid,) = rig.pids()
    m.close()
    assert gone(pid)
    m.close()
    file_store = MemoryStore(FileGraphStore(tmp_path / "x.jsonl"), 3, DAY)
    file_store.close()
    assert not file_store.memory_degraded and file_store.degraded_reason is None


# -- config selection ------------------------------------------------------------------------------------------------

def cfg_for(tmp_path, **env):
    base = {"PSA_MEMORY_FILE": str(tmp_path / "memory.jsonl"), "PSA_MCP_COMMAND": sys.executable,
            "PSA_MCP_ARGS": str(FAKE), "PSA_MEMORY_BACKEND": "mcp"}
    return load_config({**base, **env}, root=ROOT)


def test_config_defaults_select_mcp_with_ten_second_timeout():
    cfg = load_config({}, root=ROOT)
    assert cfg.memory_backend == "mcp" and cfg.mcp_command == "node" and cfg.mcp_call_timeout_s == 10
    assert cfg.mcp_args == ("mcp/node_modules/@modelcontextprotocol/server-memory/dist/index.js",)


def test_config_env_overrides_and_validation():
    cfg = load_config({"PSA_MCP_ARGS": "a 'b c'", "PSA_MCP_TIMEOUT_S": "3", "PSA_MEMORY_BACKEND": "file"}, root=ROOT)
    assert cfg.mcp_args == ("a", "b c") and cfg.mcp_call_timeout_s == 3 and cfg.memory_backend == "file"
    with pytest.raises(ConfigError, match="memory_backend"):
        load_config({"PSA_MEMORY_BACKEND": "sqlite"}, root=ROOT)
    with pytest.raises(ConfigError, match="mcp_call_timeout_s"):
        load_config({"PSA_MCP_TIMEOUT_S": "0"}, root=ROOT)
    with pytest.raises(ConfigError, match="mcp_command"):
        load_config({"PSA_MCP_COMMAND": " "}, root=ROOT)
    with pytest.raises(ConfigError, match="PSA_MCP_TIMEOUT_S|mcp_call_timeout_s"):
        load_config({"PSA_MCP_TIMEOUT_S": "soon"}, root=ROOT)
    with pytest.raises(ConfigError):
        load_config({"PSA_MCP_ARGS": "'unclosed"}, root=ROOT)


def test_file_backend_never_starts_a_server(tmp_path):
    m = open_memory(cfg_for(tmp_path, PSA_MEMORY_BACKEND="file", PSA_MCP_COMMAND=str(tmp_path / "nope")), today=DAY)
    assert isinstance(m.graph, FileGraphStore)
    m.save_preference("game", "x")
    assert m.load_preferences() == {"game": "x"} and not m.memory_degraded


def test_mcp_backend_from_config_round_trips_and_shuts_down(tmp_path):
    cfg = cfg_for(tmp_path, FAKE_MEMORY_FILE="ignored")
    events = []
    # the fake reads its file from FAKE_MEMORY_FILE: pass it in the server env through the process env of the client
    m = open_memory(cfg, on_event=lambda e, **f: events.append(e), today=DAY)
    assert isinstance(m.graph, FallbackGraphStore)
    m.graph.primary.client.env["FAKE_MEMORY_FILE"] = str(cfg.memory_file)
    try:
        m.save_preference("stakes", "NL100")
        assert m.load_preferences() == {"stakes": "NL100"} and not m.memory_degraded
        assert events[0] == "mcp_connect" and "mcp_call" in events
    finally:
        m.close()
    assert not m.graph.primary.client.connected


def test_mcp_backend_with_a_missing_server_degrades_not_raises(tmp_path):
    cfg = cfg_for(tmp_path, PSA_MCP_COMMAND=str(tmp_path / "missing"))
    m = open_memory(cfg, today=DAY)
    m.save_preference("game", "x")
    assert m.memory_degraded and m.load_preferences() == {"game": "x"}
    m.close()


# -- the real pinned server ------------------------------------------------------------------------------------------

needs_node = pytest.mark.skipif(not (REAL_SERVER.exists() and __import__("shutil").which("node")),
                                reason="node or mcp/node_modules is missing (run npm install --prefix mcp)")


@pytest.mark.needs_node
@needs_node
def test_real_memory_server_round_trip(tmp_path):
    cfg = load_config({"PSA_MEMORY_FILE": str(tmp_path / "real.jsonl")}, root=ROOT)
    m = open_memory(cfg, today=DAY)
    try:
        m.save_preference("game", "6-max NL25")
        m.log_topics(["pot_odds", "rfi"])
        m.log_hand({"position": "CO", "hero_cards": "QcQd", "action": "3bet"})
        assert not m.memory_degraded, m.degraded_reason
        view = m.view()
        assert view["preferences"] == {"game": "6-max NL25"} and view["recent_hands"] == ["CO QQ 3bet"]
        assert {t["topic"] for t in view["study_log"]} == {"pot_odds", "rfi"}
        assert m.wipe().verified_empty and not m.memory_degraded
    finally:
        m.close()
