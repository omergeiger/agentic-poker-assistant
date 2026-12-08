"""Post-session memory (DESIGN 4.5, ADR-4): the learner's preferences, a capped study log and a few recent hands.

`MemoryStore` owns the schema (three fixed entities, key=value observations, caps, validation) over an abstract
`GraphStore` that offers the Memory MCP server's tool operations (`create_entities`, `add_observations`,
`delete_observations`, `delete_entities`, `read_graph`). `FileGraphStore` is a real implementation of those operations
over the server's own JSONL format. `McpGraphStore` is the MCP-backed store (increment 6, ADR-17) and
`FallbackGraphStore` wraps it so a failure switches, for the rest of the process, to the same JSONL file with
`memory_degraded` set (the Memory server writes that very file, so nothing is lost).

Privacy and D2: nothing secret is stored (values are checked with the same filter as `note_preference`), hole cards are
reduced to a hand class and kept only up to `memory_max_hands` (0 stores none), and only preferences are ever sent to the
model. Memory is never a number source: the agent's output gate does not count it as one.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable, Protocol

from .cards import CardError, parse_cards
from .tools.local import MAX_VALUE_CHARS, PREFERENCE_KEYS, looks_secret

LEARNER, STUDY_LOG, RECENT_HANDS = "learner", "study_log", "recent_hands"
ENTITY_TYPES = {LEARNER: "learner_profile", STUDY_LOG: "study_log", RECENT_HANDS: "hand_log"}
MAX_TOPICS = 30
MAX_HAND_CHARS = 60
_RANKS = "AKQJT98765432"


class MemoryStoreError(Exception):
    """Base of the memory errors."""


class MemoryUnavailable(MemoryStoreError):
    """The store could not be read or written; the agent keeps answering with session-only memory."""


class MemoryRejected(MemoryStoreError):
    """A value was refused by validation (secret-like, too long, unknown key); nothing was stored."""


class GraphStore(Protocol):
    def read_graph(self) -> dict: ...
    def create_entities(self, entities: list[dict]) -> None: ...
    def add_observations(self, additions: list[dict]) -> None: ...
    def delete_observations(self, deletions: list[dict]) -> None: ...
    def delete_entities(self, names: list[str]) -> None: ...


class FileGraphStore:
    """The Memory server's JSONL graph (`{"type": "entity", "name", "entityType", "observations"}` per line) in a file.
    Writes are atomic (temp file in the same folder, then rename); an unreadable file raises `MemoryUnavailable`."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def _load(self) -> list[dict]:
        if not self.path.exists():
            return []
        entities: list[dict] = []
        try:
            for n, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                rec = json.loads(line)
                if isinstance(rec, dict) and rec.get("type") == "entity":
                    entities.append({"name": str(rec["name"]), "entityType": str(rec.get("entityType", "")),
                                     "observations": [str(o) for o in rec.get("observations", [])]})
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise MemoryUnavailable(f"memory file {self.path} is unreadable: {type(e).__name__}") from None
        return entities

    def _save(self, entities: list[dict]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".memory-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    for e in entities:
                        f.write(json.dumps({"type": "entity", **e}, sort_keys=True) + "\n")
                os.replace(tmp, self.path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
        except OSError as e:
            raise MemoryUnavailable(f"memory file {self.path} cannot be written: {type(e).__name__}") from None

    def read_graph(self) -> dict:
        return {"entities": self._load(), "relations": []}

    def create_entities(self, entities: list[dict]) -> None:
        current = self._load()
        known = {e["name"] for e in current}
        for e in entities:
            if e["name"] not in known:
                current.append({"name": e["name"], "entityType": e["entityType"],
                                "observations": list(e.get("observations", []))})
                known.add(e["name"])
        self._save(current)

    def add_observations(self, additions: list[dict]) -> None:
        current = self._load()
        by_name = {e["name"]: e for e in current}
        for a in additions:
            if a["entityName"] not in by_name:
                raise MemoryUnavailable(f"entity {a['entityName']!r} does not exist")
            obs = by_name[a["entityName"]]["observations"]
            obs.extend(c for c in a["contents"] if c not in obs)
        self._save(current)

    def delete_observations(self, deletions: list[dict]) -> None:
        current = self._load()
        by_name = {e["name"]: e for e in current}
        for d in deletions:
            if d["entityName"] in by_name:
                gone = set(d["observations"])
                by_name[d["entityName"]]["observations"] = [o for o in by_name[d["entityName"]]["observations"]
                                                            if o not in gone]
        self._save(current)

    def delete_entities(self, names: list[str]) -> None:
        drop = set(names)
        self._save([e for e in self._load() if e["name"] not in drop])


class McpGraphStore:
    """`GraphStore` over the Memory MCP server's tools. Connects on first use; every failure is `MemoryUnavailable`."""

    def __init__(self, client):
        self.client = client

    def _call(self, tool: str, arguments: dict | None = None) -> Any:
        from .mcp_client import MCPError   # local import: file-only setups never need the SDK
        try:
            if not self.client.connected:
                self.client.connect()
            return self.client.call(tool, arguments)
        except MCPError as e:
            raise MemoryUnavailable(str(e)) from None

    def read_graph(self) -> dict:
        raw = self._call("read_graph")
        entities = raw.get("entities") if isinstance(raw, dict) else None
        if not isinstance(entities, list):
            raise MemoryUnavailable("MCP read_graph returned an unexpected shape")
        try:
            return {"entities": [{"name": str(e["name"]), "entityType": str(e.get("entityType", "")),
                                  "observations": [str(o) for o in e.get("observations", [])]} for e in entities]}
        except (KeyError, TypeError, AttributeError):
            raise MemoryUnavailable("MCP read_graph returned an unexpected shape") from None

    def create_entities(self, entities: list[dict]) -> None:
        self._call("create_entities", {"entities": entities})

    def add_observations(self, additions: list[dict]) -> None:
        self._call("add_observations", {"observations": additions})

    def delete_observations(self, deletions: list[dict]) -> None:
        self._call("delete_observations", {"deletions": deletions})

    def delete_entities(self, names: list[str]) -> None:
        self._call("delete_entities", {"entityNames": names})

    def close(self) -> None:
        self.client.close()


class FallbackGraphStore:
    """Primary store with a permanent fallback. The first `MemoryUnavailable` from the primary closes it, sets
    `memory_degraded` (with `degraded_reason`, emitted once as an `mcp_degraded` event) and repeats that operation on the
    fallback; every later operation goes straight to the fallback. All five operations are idempotent, so repeating a
    half-done write is safe."""

    def __init__(self, primary: GraphStore, fallback: GraphStore, on_event: Callable[..., None] | None = None):
        self.primary, self.fallback, self._sink = primary, fallback, on_event
        self.memory_degraded = False
        self.degraded_reason: str | None = None

    def _run(self, name: str, *args):
        if not self.memory_degraded:
            try:
                return getattr(self.primary, name)(*args)
            except MemoryUnavailable as e:
                self._degrade(str(e))
        return getattr(self.fallback, name)(*args)

    def _degrade(self, reason: str) -> None:
        self.memory_degraded, self.degraded_reason = True, reason
        close = getattr(self.primary, "close", None)
        if close is not None:
            try:
                close()
            except Exception:  # noqa: BLE001 - already degrading
                pass
        if self._sink is not None:
            try:
                self._sink("mcp_degraded", reason=reason, fallback="jsonl")
            except Exception:  # noqa: BLE001
                pass

    def read_graph(self) -> dict:
        return self._run("read_graph")

    def create_entities(self, entities: list[dict]) -> None:
        self._run("create_entities", entities)

    def add_observations(self, additions: list[dict]) -> None:
        self._run("add_observations", additions)

    def delete_observations(self, deletions: list[dict]) -> None:
        self._run("delete_observations", deletions)

    def delete_entities(self, names: list[str]) -> None:
        self._run("delete_entities", names)

    def close(self) -> None:
        close = getattr(self.primary, "close", None)
        if close is not None:
            close()


def hand_class(hero_cards: str) -> str:
    """`AsKh` -> `AKo`, `QcQd` -> `QQ`: the hand class, never the exact cards."""
    cards = parse_cards(hero_cards)
    if len(cards) != 2:
        raise CardError("two cards expected")
    (r1, s1), (r2, s2) = ((c[0], c[1]) for c in cards)
    if r1 == r2:
        return r1 + r2
    hi, lo = sorted((r1, r2), key=_RANKS.index)
    return hi + lo + ("s" if s1 == s2 else "o")


def hand_summary(hand_state: dict[str, str]) -> str | None:
    """Short text such as `BTN AQo vs CO open`, or None when the state has no position and no hole cards."""
    parts: list[str] = []
    if hand_state.get("position"):
        parts.append(hand_state["position"])
    if hand_state.get("hero_cards"):
        try:
            parts.append(hand_class(hand_state["hero_cards"]))
        except CardError:
            pass
    if not parts:
        return None
    if hand_state.get("action"):
        parts.append(hand_state["action"])
    text = " ".join(" ".join(parts).split())[:MAX_HAND_CHARS].strip()
    return None if looks_secret(text) else text


@dataclass(frozen=True)
class WipeResult:
    verified_empty: bool
    entities_removed: int


class MemoryStore:
    """Schema, caps and validation over a `GraphStore`. Every store failure surfaces as `MemoryUnavailable`."""

    def __init__(self, graph: GraphStore, max_hands: int = 3, today: Callable[[], str] = lambda: date.today().isoformat()):
        if max_hands < 0:
            raise ValueError("max_hands must be 0 or more")
        self.graph, self.max_hands, self._today = graph, max_hands, today
        self._store_failed = False       # the last operation failed outright (even the JSONL file); cleared by a success

    @property
    def memory_degraded(self) -> bool:
        """True once the MCP store failed and the JSONL fallback took over (the CLI/API words this, increments 7/8)."""
        return bool(getattr(self.graph, "memory_degraded", False))

    @property
    def degraded_reason(self) -> str | None:
        return getattr(self.graph, "degraded_reason", None)

    def mcp_status(self) -> str:
        """`up`, `degraded`, `down` or `off` for `/health` (DESIGN 4.3). Never connects: `up` is an MCP-backed store that has not
        failed (the connection is lazy), `degraded` means the JSONL fallback is serving after an MCP failure, `down` is a
        store whose last operation failed even on the JSONL file, `off` is a working file-only store (MCP is not
        configured; the `none` backend has no store and `Service.health` reports `off` itself)."""
        if self._store_failed:
            return "down"
        if self.memory_degraded:
            return "degraded"
        return "up" if isinstance(self.graph, FallbackGraphStore) else "off"

    def close(self) -> None:
        """Release the store's resources (stops the MCP server process). Safe to call repeatedly."""
        close = getattr(self.graph, "close", None)
        if close is not None:
            close()

    # -- plumbing ---------------------------------------------------------------------------------------------------

    def _call(self, fn, *args):
        try:
            out = fn(*args)
        except MemoryUnavailable:
            self._store_failed = True
            raise
        except MemoryStoreError:
            raise
        except Exception as e:  # noqa: BLE001 - any store/transport failure degrades to session-only memory
            self._store_failed = True
            raise MemoryUnavailable(f"memory store failed: {type(e).__name__}") from None
        self._store_failed = False
        return out

    def _graph(self) -> dict[str, list[str]]:
        raw = self._call(self.graph.read_graph)
        return {e["name"]: list(e.get("observations", [])) for e in raw.get("entities", []) if e.get("name") in ENTITY_TYPES}

    def _ensure(self, names: tuple[str, ...]) -> dict[str, list[str]]:
        g = self._graph()
        missing = [{"name": n, "entityType": ENTITY_TYPES[n], "observations": []} for n in names if n not in g]
        if missing:
            self._call(self.graph.create_entities, missing)
            g.update({m["name"]: [] for m in missing})
        return g

    # -- preferences ------------------------------------------------------------------------------------------------

    @staticmethod
    def check_preference(key: str, value: str) -> str:
        if key not in PREFERENCE_KEYS:
            raise MemoryRejected(f"preference key {key!r} is not one of {PREFERENCE_KEYS}")
        v = " ".join(value.split()) if isinstance(value, str) else ""
        if not v or len(v) > MAX_VALUE_CHARS or looks_secret(v):
            raise MemoryRejected("preference value is empty, too long or looks like a secret")
        return v

    def load_preferences(self) -> dict[str, str]:
        """Valid `pref:key=value` observations only (a hand-edited file cannot inject a bad key or a secret)."""
        out: dict[str, str] = {}
        for obs in self._graph().get(LEARNER, []):
            if obs.startswith("pref:") and "=" in obs:
                key, _, value = obs[5:].partition("=")
                try:
                    out[key] = self.check_preference(key, value)
                except MemoryRejected:
                    continue
        return out

    def save_preference(self, key: str, value: str) -> None:
        """One observation per key: the old one is deleted, then the new one added."""
        v = self.check_preference(key, value)
        g = self._ensure((LEARNER,))
        old = [o for o in g[LEARNER] if o.startswith(f"pref:{key}=")]
        if old:
            self._call(self.graph.delete_observations, [{"entityName": LEARNER, "observations": old}])
        self._call(self.graph.add_observations, [{"entityName": LEARNER, "contents": [f"pref:{key}={v}"]}])

    # -- study log --------------------------------------------------------------------------------------------------

    def log_topics(self, topics: list[str]) -> int:
        """Record `topic:<name>|<date>` per topic (a repeated topic moves to the newest slot); cap 30, oldest dropped."""
        clean: list[str] = []
        for t in topics:
            name = " ".join(str(t).split())
            if name and len(name) <= MAX_VALUE_CHARS and "|" not in name and not looks_secret(name) and name not in clean:
                clean.append(name)
        if not clean:
            return 0
        g = self._ensure((STUDY_LOG,))
        existing = g[STUDY_LOG]
        stale = [o for o in existing if o.startswith("topic:") and o[6:].rpartition("|")[0] in clean]
        if stale:
            self._call(self.graph.delete_observations, [{"entityName": STUDY_LOG, "observations": stale}])
        kept = [o for o in existing if o not in stale]
        new = [f"topic:{n}|{self._today()}" for n in clean]
        self._call(self.graph.add_observations, [{"entityName": STUDY_LOG, "contents": new}])
        overflow = kept + new
        if len(overflow) > MAX_TOPICS:
            self._call(self.graph.delete_observations,
                       [{"entityName": STUDY_LOG, "observations": overflow[:len(overflow) - MAX_TOPICS]}])
        return len(new)

    # -- recent hands -----------------------------------------------------------------------------------------------

    def log_hand(self, hand_state: dict[str, str]) -> bool:
        """Store a short hand summary, keeping at most `max_hands`. With 0 nothing is stored and old hands are removed."""
        summary = hand_summary(hand_state) if self.max_hands > 0 else None
        hands = self._graph().get(RECENT_HANDS, [])
        added = False
        if summary and summary not in hands:
            self._ensure((RECENT_HANDS,))
            self._call(self.graph.add_observations, [{"entityName": RECENT_HANDS, "contents": [summary]}])
            hands, added = hands + [summary], True
        if len(hands) > self.max_hands:
            self._call(self.graph.delete_observations,
                       [{"entityName": RECENT_HANDS, "observations": hands[:len(hands) - self.max_hands]}])
        return added

    # -- view and wipe ----------------------------------------------------------------------------------------------

    def view(self) -> dict:
        """What `/memory` and `GET /memory` show: `{preferences, study_log, recent_hands}`."""
        g = self._graph()
        log = []
        for o in g.get(STUDY_LOG, []):
            if o.startswith("topic:"):
                name, _, day = o[6:].rpartition("|")
                log.append({"topic": name, "date": day})
        return {"preferences": self.load_preferences(), "study_log": log, "recent_hands": list(g.get(RECENT_HANDS, []))}

    def wipe(self) -> WipeResult:
        """Delete the three entities, then read the graph back: success only if none is left (never trust the delete)."""
        before = self._graph()
        self._call(self.graph.delete_entities, list(ENTITY_TYPES))
        after = self._graph()
        return WipeResult(not after, len(before))


def file_memory(path: Path, max_hands: int = 3, today: Callable[[], str] | None = None) -> MemoryStore:
    """A `MemoryStore` over a JSONL file (tests, the eval harness's temp store, and `mcp` disabled)."""
    return MemoryStore(FileGraphStore(path), max_hands, today or (lambda: date.today().isoformat()))


def tracer_sink(tracer, session: str = "memory", trace_id: str = "mcp") -> Callable[..., None]:
    """An MCP event callback that writes `mcp_connect`, `mcp_call` and `mcp_degraded` records to a `Tracer`."""
    return lambda event, **fields: tracer.record(session, trace_id, event, **fields)


def open_memory(cfg, on_event: Callable[..., None] | None = None,
                today: Callable[[], str] | None = None) -> MemoryStore | None:
    """The post-session store chosen by config (`memory_backend`): `file` is the JSONL file alone; `mcp` is the Memory MCP
    server over stdio (one connection, opened on first use, closed by `MemoryStore.close()` or at exit) with the same
    JSONL file as the fallback. Nothing connects here, so a missing server shows up as `memory_degraded` on first use.
    `none` returns None: no store, no file, no MCP client (the module is not even imported)."""
    if cfg.memory_backend == "none":
        return None
    fallback = FileGraphStore(cfg.memory_file)
    day = today or (lambda: date.today().isoformat())
    if cfg.memory_backend == "file":
        return MemoryStore(fallback, cfg.memory_max_hands, day)
    from .mcp_client import MCPClient, server_env
    client = MCPClient(cfg.mcp_command, cfg.mcp_args, env=server_env(cfg.memory_file), cwd=cfg.root,
                       call_timeout_s=cfg.mcp_call_timeout_s, on_event=on_event)
    return MemoryStore(FallbackGraphStore(McpGraphStore(client), fallback, on_event), cfg.memory_max_hands, day)
