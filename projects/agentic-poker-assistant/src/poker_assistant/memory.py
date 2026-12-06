"""Post-session memory (DESIGN 4.5, ADR-4): the learner's preferences, a capped study log and a few recent hands.

`MemoryStore` owns the schema (three fixed entities, key=value observations, caps, validation) over an abstract
`GraphStore` that offers the Memory MCP server's tool operations (`create_entities`, `add_observations`,
`delete_observations`, `delete_entities`, `read_graph`). `FileGraphStore` is a real implementation of those operations
over the server's own JSONL format; increment 6 adds the MCP-backed store behind the same interface.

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
from typing import Callable, Protocol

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

    # -- plumbing ---------------------------------------------------------------------------------------------------

    def _call(self, fn, *args):
        try:
            return fn(*args)
        except MemoryStoreError:
            raise
        except Exception as e:  # noqa: BLE001 - any store/transport failure degrades to session-only memory
            raise MemoryUnavailable(f"memory store failed: {type(e).__name__}") from None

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
