"""`MemoryStore.mcp_status()` for /health (DESIGN 4.3, increment 8 needs it): up | degraded | down, never connects."""
import sys
from pathlib import Path

import pytest

from poker_assistant.mcp_client import MCPClient
from poker_assistant.memory import FallbackGraphStore, FileGraphStore, McpGraphStore, MemoryStore, file_memory

ROOT = Path(__file__).resolve().parent.parent
FAKE = ROOT / "tests" / "fixtures" / "fake_memory_server.py"


def mcp_store(tmp_path, command=sys.executable, args=None):
    client = MCPClient(command, [str(FAKE)] if args is None else args, env={"MEMORY_FILE_PATH": str(tmp_path / "m.jsonl")},
                       cwd=ROOT, call_timeout_s=5.0)
    return MemoryStore(FallbackGraphStore(McpGraphStore(client), FileGraphStore(tmp_path / "m.jsonl")), 3), client


@pytest.fixture
def stores(tmp_path):
    made = []

    def make(**kw):
        store, client = mcp_store(tmp_path, **kw)
        made.append(store)
        return store

    yield make
    for s in made:
        s.close()


def test_file_backend_is_down(tmp_path):
    store = file_memory(tmp_path / "m.jsonl")
    assert store.mcp_status() == "down"
    store.save_preference("stakes", "NL50")
    assert store.mcp_status() == "down"


def test_mcp_store_is_up_before_first_use_and_status_never_connects(tmp_path, stores):
    store = stores()
    assert store.mcp_status() == "up"
    assert not (tmp_path / "m.jsonl.connects").exists()          # no server was spawned by asking


def test_mcp_store_stays_up_after_a_working_call(tmp_path, stores):
    store = stores()
    store.save_preference("stakes", "NL50")
    assert store.mcp_status() == "up" and store.memory_degraded is False
    assert len((tmp_path / "m.jsonl.connects").read_text().split()) == 1


def test_connect_failure_is_degraded_and_the_fallback_still_works(stores):
    store = stores(command="/nonexistent/command-xyz", args=[])
    assert store.mcp_status() == "up"
    store.save_preference("stakes", "NL50")                       # first use: MCP fails, JSONL serves
    assert store.mcp_status() == "degraded"
    assert store.load_preferences() == {"stakes": "NL50"}


def test_file_only_store_that_fails_is_down(tmp_path):
    bad = tmp_path / "is_a_dir"
    bad.mkdir()
    store = MemoryStore(FileGraphStore(bad), 3)
    with pytest.raises(Exception):
        store.load_preferences()
    assert store.mcp_status() == "down"
    good = tmp_path / "ok.jsonl"
    (good).write_text("")
    store2 = MemoryStore(FileGraphStore(good), 3)
    store2.load_preferences()
    assert store2.mcp_status() == "down"                          # file backend is down even when it works


def test_degraded_store_whose_jsonl_also_fails_is_down(tmp_path):
    class Dead:
        def __getattr__(self, name):
            def boom(*a):
                from poker_assistant.memory import MemoryUnavailable
                raise MemoryUnavailable("primary dead")
            return boom

    bad = tmp_path / "is_a_dir"
    bad.mkdir()
    store = MemoryStore(FallbackGraphStore(Dead(), FileGraphStore(bad)), 3)
    with pytest.raises(Exception):
        store.load_preferences()
    assert store.memory_degraded and store.mcp_status() == "down"


def test_close_is_safe_after_status(tmp_path, stores):
    store = stores()
    store.mcp_status()
    store.close()
    store.close()
