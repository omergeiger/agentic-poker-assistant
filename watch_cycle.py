#!/usr/bin/env python3
"""Live view of the running loop cycle: orchestrator plus every sub-agent.

Follows the transcripts that headless `claude -p` sessions write under
~/.claude/projects/<encoded repo path>/ while they run. It picks the newest
session started by loop.py (its first prompt is the AgentTeam cycle prompt),
picks up sub-agents as they start, and moves to the next cycle's session
when one appears. Interactive sessions are ignored.

Roles are not hard-coded: each sub-agent is labeled with the agent type
Claude Code records for it (`loop-plugin:<role>` -> `<role>`). Squad roles
get a fixed color in `squad` order from config.yaml; any other agent type
(a built-in such as general-purpose, or a role outside the squad) is gray.

Usage:
    python3 watch_cycle.py               # replay the cycle from its start, then follow live
    python3 watch_cycle.py --history 20  # replay only the last 20 events, then follow
    python3 watch_cycle.py --history 0   # only new events
    python3 watch_cycle.py --full        # longer lines
    python3 watch_cycle.py --repo PATH   # watch the loop running in another checkout

Stdlib only. Ctrl-C to quit.
"""

from __future__ import annotations  # `X | None` annotations on Python 3.9 (macOS system python3)

import argparse
import glob
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"
# The first line of src/resources/PROMPT.md; /adapt keeps it.
CYCLE_MARKER = "AgentTeam - Cycle Prompt"
POLL_SECONDS = 1.0
PLUGIN_PREFIX = "loop-plugin:"
UNRESOLVED = "sub-agent"  # label until the sub-agent's .meta.json is readable

# Set by configure(); module defaults watch the checkout this file sits in.
REPO_ROOT = Path(__file__).parent.resolve()
OUTPUTS_DIR = REPO_ROOT / "auto-outputs"
SQUAD: list[str] = []

FIXED_COLORS = {
    "orchestrator": "\033[1;37m",
    "loop": "\033[1;33m",
}
# No yellow: it is the loop.log color.
ROLE_PALETTE = ["\033[36m", "\033[35m", "\033[32m", "\033[34m", "\033[31m", "\033[96m", "\033[95m", "\033[92m", "\033[94m", "\033[91m"]
OTHER_COLOR = "\033[90m"  # built-in agents, roles outside the squad, unresolved
DIM = "\033[2m"
RESET = "\033[0m"


def configure(repo: Path) -> None:
    """Point the watcher at a checkout: its loop.log and its squad."""
    global REPO_ROOT, OUTPUTS_DIR, SQUAD
    REPO_ROOT = repo.resolve()
    OUTPUTS_DIR = REPO_ROOT / "auto-outputs"
    SQUAD = load_squad(REPO_ROOT)


def load_squad(repo: Path) -> list[str]:
    """Squad role names in config.yaml order (stdlib only: no YAML parser).

    Handles `squad: [a, b]` and a block list of `- name` items. Falls back to
    the loop-plugin agent files, sorted, when config.yaml lists none.
    """
    squad: list[str] = []
    try:
        lines = (repo / "config.yaml").read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for i, line in enumerate(lines):
        m = re.match(r"squad:\s*(.*)$", line)
        if not m:
            continue
        rest = m.group(1).split("#", 1)[0].strip()
        if rest.startswith("["):
            squad = [x.strip().strip("'\"") for x in rest.strip("[]").split(",") if x.strip()]
        else:
            for item in lines[i + 1:]:
                im = re.match(r"\s+-\s*([^#]+)", item)
                if im:
                    squad.append(im.group(1).strip().strip("'\""))
                elif item.strip() and not item.lstrip().startswith("#"):
                    break
        break
    if not squad:
        squad = sorted(p.stem for p in (repo / "src" / "resources" / "loop-plugin" / "agents").glob("*.md"))
    return squad


def color_for(label: str) -> str:
    if label in FIXED_COLORS:
        return FIXED_COLORS[label]
    if label in SQUAD:
        return ROLE_PALETTE[SQUAD.index(label) % len(ROLE_PALETTE)]
    return OTHER_COLOR


def encode_path(path: Path) -> str:
    """Claude Code's transcript folder name for a cwd: every non-alphanumeric is '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def sessions_dirs(repo: Path) -> list[Path]:
    """Transcript folders for the checkout: the encoded name, plus `<encoded>.<hash>`
    variants Claude Code uses for some paths. Not a bare prefix match:
    `team` would also match `team-v2`."""
    enc = encode_path(repo)
    candidates = [CLAUDE_PROJECTS / enc] + sorted(CLAUDE_PROJECTS.glob(glob.escape(enc) + ".*"))
    return [d for d in candidates if d.is_dir()]


_cycle_verdicts: dict[Path, bool] = {}


def is_cycle_session(path: Path) -> bool:
    """True if the session's first user prompt is the loop's cycle prompt.

    Reads bytes, so a poll that lands mid-character while the prompt is being
    written cannot raise. A verdict is cached once the first user record is
    seen: it never changes, and it saves re-reading the prompt every poll.
    """
    if path in _cycle_verdicts:
        return _cycle_verdicts[path]
    try:
        with path.open("rb") as f:
            for _ in range(40):
                line = f.readline()
                if not line.endswith(b"\n"):
                    return False  # end of file or a line still being written: decide later
                try:
                    rec = json.loads(line.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                if not isinstance(rec, dict) or rec.get("type") != "user":
                    continue
                content = rec.get("message", {}).get("content")
                if isinstance(content, list):
                    content = " ".join(c.get("text", "") for c in content if isinstance(c, dict))
                verdict = CYCLE_MARKER in str(content)[:500]
                _cycle_verdicts[path] = verdict
                return verdict
    except OSError:
        pass
    return False


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:  # deleted between the glob and the stat
        return 0.0


def latest_cycle_session(dirs: list[Path]) -> Path | None:
    sessions = [p for d in dirs for p in d.glob("*.jsonl")]
    for path in sorted(sessions, key=_mtime, reverse=True)[:10]:
        if is_cycle_session(path):
            return path
    return None


def role_for(sub_path: Path) -> str:
    """The sub-agent's role from its .meta.json: `loop-plugin:<role>` -> `<role>`.

    Built-in agent types (general-purpose, Explore, ...) keep their own name.
    Returns UNRESOLVED while the meta file is missing or incomplete.
    """
    meta = sub_path.with_name(sub_path.name.replace(".jsonl", ".meta.json"))
    try:
        agent_type = str(json.loads(meta.read_text(encoding="utf-8")).get("agentType", ""))
    except (OSError, ValueError):  # ValueError covers JSON and Unicode decode errors
        return UNRESOLVED
    if agent_type.startswith(PLUGIN_PREFIX):
        agent_type = agent_type[len(PLUGIN_PREFIX):]
    return agent_type or UNRESOLVED


def describe_tool(block: dict, width: int) -> str:
    name = block.get("name", "?")
    inp = block.get("input", {}) or {}
    if name in ("Agent", "Task"):
        detail = f"{inp.get('subagent_type', '')} - {inp.get('description', '')}"
    else:
        detail = next(
            (str(inp[k]) for k in ("description", "skill", "file_path", "command", "query", "url", "pattern", "path") if inp.get(k)),
            "",
        )
    detail = detail.replace("\n", " ")
    return f"🔧 {name} {detail[:width]}"


def format_record(rec: dict, width: int) -> list[str]:
    if rec.get("type") != "assistant":
        return []
    out = []
    for block in rec.get("message", {}).get("content", []) or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and block.get("text", "").strip():
            out.append("💬 " + block["text"].strip().replace("\n", " ")[: width + 60])
        elif block.get("type") == "tool_use":
            out.append(describe_tool(block, width))
    return out


def active_project(repo: Path) -> str | None:
    """`active_project` from config.yaml (stdlib only: no YAML parser)."""
    try:
        text = (repo / "config.yaml").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"^active_project:\s*['\"]?([^'\"#\s]+)", text, re.MULTILINE)
    return m.group(1) if m else None


def loop_log_follower(current: "Follower | None") -> "Follower | None":
    """Follower on the active project's loop.log, from its current end.

    Called every poll: keeps `current` while active_project is unchanged, and
    switches when /adapt points config.yaml at another project. The file need
    not exist yet; read_lines returns nothing until loop.py creates it.
    """
    project = active_project(REPO_ROOT)
    if project is None:
        return current
    path = OUTPUTS_DIR / project / "logs" / "loop.log"
    if current is not None and current.path == path:
        return current
    fol = Follower(path, "loop")
    try:
        fol.offset = path.stat().st_size
    except OSError:
        fol.offset = 0  # not created yet: show it from its first line
    return fol


def loop_log_events(fol: "Follower | None") -> list[tuple[datetime, str, str]]:
    """New loop.log lines (cycle start, result, signal), stamped with the current time."""
    if fol is None:
        return []
    now = datetime.now().astimezone()
    return [(now, "loop", "🔁 " + line.split("] ", 1)[-1]) for line in fol.read_lines() if "Cycle #" in line]


class Follower:
    def __init__(self, path: Path, label: str):
        self.path = path
        self.label = label
        self.offset = 0  # bytes
        self.buffer = b""
        self.inode: int | None = None  # the file we are reading; changes when loop.py rotates loop.log

    def read_lines(self) -> list[str]:
        """Complete lines appended since the last read.

        Reads bytes and decodes only whole lines: a poll can land while the
        writer is mid-line, and possibly mid-character (Hebrew is 2 bytes per
        letter), which would make a text-mode read raise UnicodeDecodeError.

        If the path now names a different file (rotated) or a shorter one
        (truncated), reading starts again from its beginning.
        """
        try:
            with self.path.open("rb") as f:
                st = os.fstat(f.fileno())
                if (self.inode is not None and st.st_ino != self.inode) or st.st_size < self.offset:
                    self.offset = 0
                    self.buffer = b""
                self.inode = st.st_ino
                f.seek(self.offset)
                chunk = f.read()
                self.offset += len(chunk)
        except OSError:
            return []
        self.buffer += chunk
        lines = self.buffer.split(b"\n")
        self.buffer = lines.pop()  # keep a partial last line for the next read
        return [line.decode("utf-8", errors="replace") for line in lines]

    def read_new(self) -> list[dict]:
        recs = []
        for line in self.read_lines():
            try:
                recs.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        return recs


def event_time(rec: dict) -> datetime:
    """The record's own timestamp in local time (falls back to now)."""
    ts = rec.get("timestamp")
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    except (AttributeError, ValueError):
        return datetime.now().astimezone()


def collect(fol: "Follower", width: int) -> list[tuple[datetime, str, str]]:
    """New events from one transcript as (time, label, line)."""
    return [(event_time(rec), fol.label, line) for rec in fol.read_new() for line in format_record(rec, width)]


def emit(events: list[tuple[datetime, str, str]]) -> None:
    """Print events in time order, across the orchestrator and all sub-agents."""
    for when, label, line in sorted(events, key=lambda e: e[0]):
        print(f"{DIM}{when:%H:%M:%S}{RESET} {color_for(label)}[{label}]{RESET} {line}", flush=True)


def main() -> None:
    p = argparse.ArgumentParser(description="Live view of the running loop cycle.")
    p.add_argument(
        "--history", type=int, default=None, metavar="N",
        help="on attach, show only the last N events of the cycle so far (default: everything since the cycle started)",
    )
    p.add_argument("--full", action="store_true", help="show longer lines")
    p.add_argument(
        "--repo", type=Path, default=REPO_ROOT, metavar="PATH",
        help="checkout the loop runs in (default: the one this file is in; set it when running from a git worktree)",
    )
    args = p.parse_args()
    width = 400 if args.full else 140
    configure(args.repo)

    session = None
    waiting_shown = False
    followers: dict[Path, Follower] = {}
    loop_fol = loop_log_follower(None)
    print(f"{DIM}Watching {REPO_ROOT} (transcripts: {CLAUDE_PROJECTS / encode_path(REPO_ROOT)}*; Ctrl-C to quit){RESET}", flush=True)

    def sub_agents(sess: Path) -> list[Path]:
        return sorted((sess.parent / sess.stem / "subagents").glob("agent-*.jsonl"))

    try:
        while True:
            events: list[tuple[datetime, str, str]] = []
            latest = latest_cycle_session(sessions_dirs(REPO_ROOT))
            if latest and latest != session:
                # New cycle: replay everything so far, merged in time order.
                session = latest
                followers.clear()
                print(f"\n{DIM}=== cycle session {session.stem} ==={RESET}", flush=True)
                followers[session] = Follower(session, "orchestrator")
                for sub in sub_agents(session):
                    followers[sub] = Follower(sub, role_for(sub))
                backlog = [e for fol in followers.values() for e in collect(fol, width)]
                backlog.sort(key=lambda e: e[0])
                if args.history is not None:
                    backlog = backlog[-args.history:] if args.history > 0 else []
                emit(backlog)
                print(f"{DIM}--- live ---{RESET}", flush=True)

            loop_fol = loop_log_follower(loop_fol)
            events += loop_log_events(loop_fol)
            if session:
                for sub in sub_agents(session):
                    if sub not in followers:  # sub-agent started since the last poll
                        followers[sub] = Follower(sub, role_for(sub))
                for fol in followers.values():
                    if fol.label == UNRESOLVED:  # its .meta.json may land after the .jsonl
                        fol.label = role_for(fol.path)
                for fol in list(followers.values()):
                    events += collect(fol, width)
            if session or events:
                emit(events)
            if not session and not waiting_shown:
                print(f"{DIM}No cycle session yet; waiting...{RESET}", flush=True)
                waiting_shown = True

            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
