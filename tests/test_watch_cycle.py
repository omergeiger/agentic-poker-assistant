"""Tests for watch_cycle - the live cycle viewer (transcript tailing)."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import watch_cycle
from watch_cycle import Follower, format_record, loop_log_events, loop_log_follower

REPO_ROOT = Path(__file__).resolve().parent.parent


def _record(text: str) -> bytes:
    rec = {"type": "assistant", "timestamp": "2026-12-04T19:40:00Z",
           "message": {"content": [{"type": "text", "text": text}]}}
    return (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8")


class FollowerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "session.jsonl"
        self.path.write_bytes(b"")

    def tearDown(self):
        self._tmp.cleanup()

    def _append(self, data: bytes):
        with self.path.open("ab") as f:
            f.write(data)

    def test_poll_mid_hebrew_character_does_not_crash(self):
        # A poll that lands while the writer is inside a 2-byte Hebrew letter.
        data = _record("שלום, נפתור את המשוואה")
        cut = data.index("ש".encode("utf-8")) + 1  # one byte into the letter
        self._append(data[:cut])
        fol = Follower(self.path, "orchestrator")
        self.assertEqual(fol.read_new(), [])
        self._append(data[cut:])
        recs = fol.read_new()
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["message"]["content"][0]["text"], "שלום, נפתור את המשוואה")

    def test_partial_line_is_kept_until_newline(self):
        data = _record("first") + _record("second")
        split = len(_record("first")) + 10
        self._append(data[:split])
        fol = Follower(self.path, "orchestrator")
        self.assertEqual([r["message"]["content"][0]["text"] for r in fol.read_new()], ["first"])
        self._append(data[split:])
        self.assertEqual([r["message"]["content"][0]["text"] for r in fol.read_new()], ["second"])
        self.assertEqual(fol.read_new(), [])

    def test_offset_counts_bytes(self):
        data = _record("משולש ישר זווית")
        self._append(data)
        fol = Follower(self.path, "orchestrator")
        fol.read_new()
        self.assertEqual(fol.offset, len(data))

    def test_invalid_json_line_is_skipped(self):
        self._append(b"not json\n" + _record("ok"))
        recs = Follower(self.path, "orchestrator").read_new()
        self.assertEqual(len(recs), 1)

    def test_missing_file_returns_nothing(self):
        fol = Follower(self.path.with_name("missing.jsonl"), "orchestrator")
        self.assertEqual(fol.read_new(), [])


class LoopLogTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = watch_cycle.OUTPUTS_DIR
        watch_cycle.OUTPUTS_DIR = Path(self._tmp.name)
        self.log = Path(self._tmp.name) / "team" / "logs" / "loop.log"
        self.log.parent.mkdir(parents=True)
        self._orig_active = watch_cycle.active_project
        watch_cycle.active_project = lambda repo: "team"

    def tearDown(self):
        watch_cycle.OUTPUTS_DIR = self._orig
        watch_cycle.active_project = self._orig_active
        self._tmp.cleanup()

    def test_starts_at_end_and_reports_only_new_cycle_lines(self):
        # Existing content with multi-byte text: the byte offset must land at the end.
        self.log.write_text("[2026-12-04 21:00:00] note: עברית\n[2026-12-04 21:00:01] === Cycle #17 START ===\n",
                            encoding="utf-8")
        fol = loop_log_follower(None)
        self.assertEqual(loop_log_events(fol), [])
        with self.log.open("a", encoding="utf-8") as f:
            f.write("[2026-12-04 21:38:31] === Cycle #18 START ===\n[2026-12-04 21:38:32] other line\n")
        events = loop_log_events(fol)
        self.assertEqual([e[2] for e in events], ["🔁 === Cycle #18 START ==="])


class FormatRecordTest(unittest.TestCase):
    def test_text_and_tool_use(self):
        rec = {"type": "assistant", "message": {"content": [
            {"type": "text", "text": "line one\nline two"},
            {"type": "tool_use", "name": "Agent",
             "input": {"subagent_type": "architect", "description": "write ADR"}},
        ]}}
        self.assertEqual(format_record(rec, 140), ["💬 line one line two", "🔧 Agent architect - write ADR"])

    def test_non_assistant_ignored(self):
        self.assertEqual(format_record({"type": "user", "message": {"content": "hi"}}, 140), [])


class SessionsDirTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = watch_cycle.CLAUDE_PROJECTS
        watch_cycle.CLAUDE_PROJECTS = Path(self._tmp.name)

    def tearDown(self):
        watch_cycle.CLAUDE_PROJECTS = self._orig
        self._tmp.cleanup()

    def test_every_non_alphanumeric_becomes_dash(self):
        self.assertEqual(watch_cycle.encode_path(Path("/Users/me/my_team.v2/a b")), "-Users-me-my-team-v2-a-b")

    def test_exact_and_hash_suffixed_folders_but_not_prefix_siblings(self):
        base = Path(self._tmp.name)
        for name in ("-r-my-team", "-r-my-team.32f906fe93d006a7", "-r-my-team-adapt-test", "-r-my-teamX"):
            (base / name).mkdir()
        self.assertEqual([d.name for d in watch_cycle.sessions_dirs(Path("/r/my_team"))],
                         ["-r-my-team", "-r-my-team.32f906fe93d006a7"])

    def test_no_folder_yet(self):
        self.assertEqual(watch_cycle.sessions_dirs(Path("/r/fresh")), [])


class SquadAndColorTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self._orig = watch_cycle.SQUAD

    def tearDown(self):
        watch_cycle.SQUAD = self._orig
        self._tmp.cleanup()

    def test_block_list(self):
        (self.repo / "config.yaml").write_text(
            "active_project: x\nsquad:\n  - writer\n  # a comment\n  - 'editor'  # trailing\n\nmodel: m\n")
        self.assertEqual(watch_cycle.load_squad(self.repo), ["writer", "editor"])

    def test_flow_list(self):
        (self.repo / "config.yaml").write_text("squad: [writer, \"editor\"]\n")
        self.assertEqual(watch_cycle.load_squad(self.repo), ["writer", "editor"])

    def test_empty_squad_falls_back_to_agent_files(self):
        (self.repo / "config.yaml").write_text("squad: []\n")
        agents = self.repo / "src" / "resources" / "loop-plugin" / "agents"
        agents.mkdir(parents=True)
        for name in ("tester", "builder"):
            (agents / f"{name}.md").write_text("")
        self.assertEqual(watch_cycle.load_squad(self.repo), ["builder", "tester"])

    def test_colors_follow_squad_order_and_others_are_gray(self):
        watch_cycle.SQUAD = ["writer", "editor"]
        self.assertEqual(watch_cycle.color_for("writer"), watch_cycle.ROLE_PALETTE[0])
        self.assertEqual(watch_cycle.color_for("editor"), watch_cycle.ROLE_PALETTE[1])
        self.assertEqual(watch_cycle.color_for("general-purpose"), watch_cycle.OTHER_COLOR)
        self.assertEqual(watch_cycle.color_for(watch_cycle.UNRESOLVED), watch_cycle.OTHER_COLOR)
        self.assertEqual(watch_cycle.color_for("orchestrator"), watch_cycle.FIXED_COLORS["orchestrator"])


class RoleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.sub = Path(self._tmp.name) / "agent-a1.jsonl"
        self.meta = Path(self._tmp.name) / "agent-a1.meta.json"

    def tearDown(self):
        self._tmp.cleanup()

    def test_plugin_namespace_is_stripped(self):
        self.meta.write_text(json.dumps({"agentType": "loop-plugin:qa-engineer"}))
        self.assertEqual(watch_cycle.role_for(self.sub), "qa-engineer")

    def test_built_in_keeps_its_name(self):
        self.meta.write_text(json.dumps({"agentType": "general-purpose"}))
        self.assertEqual(watch_cycle.role_for(self.sub), "general-purpose")

    def test_unresolved_until_meta_is_complete(self):
        self.assertEqual(watch_cycle.role_for(self.sub), watch_cycle.UNRESOLVED)
        self.meta.write_text('{"agentType": "loop-plu')  # still being written
        self.assertEqual(watch_cycle.role_for(self.sub), watch_cycle.UNRESOLVED)
        self.meta.write_text(json.dumps({"agentType": "loop-plugin:writer"}))
        self.assertEqual(watch_cycle.role_for(self.sub), "writer")


class CycleSessionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        watch_cycle._cycle_verdicts.clear()

    def tearDown(self):
        watch_cycle._cycle_verdicts.clear()
        self._tmp.cleanup()

    def _session(self, name: str, prompt: str) -> tuple[Path, bytes]:
        meta = json.dumps({"type": "summary"}) + "\n"
        user = json.dumps({"type": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
        return self.dir / name, (meta + user).encode("utf-8")

    def test_cycle_and_interactive_sessions(self):
        cycle, data = self._session("c.jsonl", "# AgentTeam - Cycle Prompt\n\nשלום")
        cycle.write_bytes(data)
        other, data = self._session("i.jsonl", "hello")
        other.write_bytes(data)
        self.assertTrue(watch_cycle.is_cycle_session(cycle))
        self.assertFalse(watch_cycle.is_cycle_session(other))
        self.assertEqual(watch_cycle.latest_cycle_session([self.dir]), cycle)

    def test_prompt_cut_mid_hebrew_letter_is_decided_later(self):
        path, data = self._session("c.jsonl", "# AgentTeam - Cycle Prompt\n\nשלום")
        cut = data.index("ש".encode("utf-8")) + 1
        path.write_bytes(data[:cut])
        self.assertFalse(watch_cycle.is_cycle_session(path))
        self.assertNotIn(path, watch_cycle._cycle_verdicts)  # not cached while undecided
        path.write_bytes(data)
        self.assertTrue(watch_cycle.is_cycle_session(path))
        self.assertIn(path, watch_cycle._cycle_verdicts)


class PromptMarkerTest(unittest.TestCase):
    def test_prompt_starts_with_the_marker(self):
        first = (REPO_ROOT / "src" / "resources" / "PROMPT.md").read_text(encoding="utf-8").splitlines()[0]
        self.assertIn(watch_cycle.CYCLE_MARKER, first)


class SystemPythonTest(unittest.TestCase):
    """The README runs `python3 watch_cycle.py`; macOS /usr/bin/python3 is 3.9."""

    def test_imports_on_system_python(self):
        py = "/usr/bin/python3"
        if not Path(py).exists() or shutil.which(py) is None:
            self.skipTest("no system python3")
        result = subprocess.run([py, str(REPO_ROOT / "watch_cycle.py"), "--help"],
                                capture_output=True, text=True, cwd=REPO_ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
