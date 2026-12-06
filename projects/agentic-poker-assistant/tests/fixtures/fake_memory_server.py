"""A small stdio MCP server that mimics `@modelcontextprotocol/server-memory` (same tool names and argument shapes, same
JSONL file format), built with the same Python SDK the client uses. Test double only; needs no Node and no network.

Environment (all optional except the file):
  FAKE_MEMORY_FILE  the JSONL graph file (default: MEMORY_FILE_PATH, which `open_memory` passes, as the real server reads it)
  FAKE_CONNECT_LOG  a file that gets one line (the server's pid) per server start (default: `<graph file>.connects`)
  FAKE_CALL_LOG     a file that gets one line per tool call
  FAKE_MODE         ok (default) | slow (read_graph sleeps 5 s) | die (process exits on the first tool call)
                    | drop_tools (the required write tools are not registered)
"""
import json
import os
import time
from pathlib import Path

from mcp.server.mcpserver import MCPServer

FILE = Path(os.environ.get("FAKE_MEMORY_FILE") or os.environ["MEMORY_FILE_PATH"])
MODE = os.environ.get("FAKE_MODE", "ok")
mcp = MCPServer("fake-memory")


def _append(var: str, text: str) -> None:
    if os.environ.get(var):
        with open(os.environ[var], "a", encoding="utf-8") as f:
            f.write(text + "\n")


def _load() -> list[dict]:
    if not FILE.exists():
        return []
    out = []
    for line in FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            if rec.get("type") == "entity":
                out.append(rec)
    return out


def _save(entities: list[dict]) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text("".join(json.dumps({"type": "entity", **e}) + "\n" for e in entities), encoding="utf-8")


def _enter(name: str) -> None:
    _append("FAKE_CALL_LOG", name)
    if MODE == "die":
        os._exit(3)


@mcp.tool()
def read_graph() -> dict:
    _enter("read_graph")
    if MODE == "slow":
        time.sleep(5)
    return {"entities": [{k: e[k] for k in ("name", "entityType", "observations")} for e in _load()], "relations": []}


@mcp.tool()
def search_nodes(query: str) -> dict:
    _enter("search_nodes")
    return {"entities": [e for e in _load() if query in e["name"]], "relations": []}


@mcp.tool()
def open_nodes(names: list[str]) -> dict:
    _enter("open_nodes")
    return {"entities": [e for e in _load() if e["name"] in names], "relations": []}


def _write_tools() -> None:
    @mcp.tool()
    def create_entities(entities: list[dict]) -> dict:
        _enter("create_entities")
        cur = _load()
        known = {e["name"] for e in cur}
        new = [{"name": e["name"], "entityType": e["entityType"], "observations": list(e.get("observations", []))}
               for e in entities if e["name"] not in known]
        _save(cur + new)
        return {"entities": new}

    @mcp.tool()
    def add_observations(observations: list[dict]) -> dict:
        _enter("add_observations")
        cur = {e["name"]: e for e in _load()}
        out = []
        for o in observations:
            if o["entityName"] not in cur:
                raise ValueError(f"Entity with name {o['entityName']} not found")
            have = cur[o["entityName"]]["observations"]
            added = [c for c in o["contents"] if c not in have]
            have.extend(added)
            out.append({"entityName": o["entityName"], "addedObservations": added})
        _save(list(cur.values()))
        return {"results": out}

    @mcp.tool()
    def delete_observations(deletions: list[dict]) -> dict:
        _enter("delete_observations")
        cur = {e["name"]: e for e in _load()}
        for d in deletions:
            if d["entityName"] in cur:
                cur[d["entityName"]]["observations"] = [x for x in cur[d["entityName"]]["observations"]
                                                        if x not in d["observations"]]
        _save(list(cur.values()))
        return {"success": True}

    @mcp.tool()
    def delete_entities(entityNames: list[str]) -> dict:
        _enter("delete_entities")
        _save([e for e in _load() if e["name"] not in entityNames])
        return {"success": True}


if MODE != "drop_tools":
    _write_tools()

if __name__ == "__main__":
    with open(os.environ.get("FAKE_CONNECT_LOG") or f"{FILE}.connects", "a", encoding="utf-8") as _f:
        _f.write(f"{os.getpid()}\n")
    mcp.run("stdio")
