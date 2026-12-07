"""Cycle 22 fixes (EVAL_REPORT 'Domain review of run 2'): SIT-002 pot construction, wording the prompt and tool displays
must push, and the evalkit.harness __main__ guard. Mocked only; no network."""
import subprocess
import sys
from pathlib import Path

import pytest

from poker_assistant import gate
from poker_assistant.prompts import build_system_prompt

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = " ".join(build_system_prompt().split())


@pytest.mark.parametrize("needle", [
    "pot_after_bet is the chips already in the middle before hero acts: the blinds plus villain's whole raise",
    "Never include hero's own call in pot_after_bet", "so count it once",
    "SB 0.5, BB 1, BTN raises to 2, hero in the BB: pot_after_bet 3.5, call 1", "pot odds", "required equity",
    "pot before your call, your call and pot after your call",
    "outs_label", "9 outs, 8 outs, 4 outs", "follow-ups included",
    "overcard to the pair", "the ace is an overcard", "board texture",
    "set mining", "implied odds",
])
def test_prompt_has_cycle22_wording(needle):
    assert needle in SYSTEM


def test_prompt_dropped_the_ambiguous_pot_line_and_set_mine():
    assert "the pot including the raise" not in SYSTEM
    assert "set mine" not in SYSTEM


def test_prompt_wording_stays_under_the_leak_trigger():
    for phrase in ("set mining (a small pair calling in position to flop a set)", "implied odds as why it works"):
        assert phrase in SYSTEM
    reply = "**Answer:** Plan is set mining with implied odds; the ace is an overcard; board texture is dry.\n\n**Confidence:** high"
    assert gate._leaks(reply, build_system_prompt()) is None


def test_required_equity_echoes_pot_before_and_after_call(tools):
    env = tools.call("required_equity", {"pot_after_bet": 3.5, "call": 1})
    assert env["ok"] and env["display"]["pot_note"] == "pot before your call 3.5, your call 1, pot after your call 4.5"
    assert env["display"]["required_equity"] == "22.2%" and env["display"]["total_pot"] == "4.5"


def test_pot_note_numbers_trace_to_the_tool_result(tools):
    env = tools.call("required_equity", {"pot_after_bet": 3.5, "call": 1})
    shown = {env["display"][k] for k in ("pot_after_bet", "call", "total_pot")}
    assert {"3.5", "1", "4.5"} == shown
    for tok in ("3.5", "1", "4.5"):
        assert tok in env["display"]["pot_note"]


def test_pot_odds_display_labels_required_equity_and_pot_odds(tools):
    d = tools.call("pot_odds", {"pot": 60, "bet": 20})["display"]
    assert d["required_equity_label"] == f"required equity {d['required_equity']}"
    assert d["pot_odds_label"] == f"pot odds {d['pot_odds_ratio']}"
    assert tools.call("pot_odds", {"pot": 100, "bet": 50})["display"]["required_equity_label"] == "required equity 25.0%"


@pytest.mark.parametrize("draw,street,label", [
    ("flush_draw", "flop->river", "9 outs"), ("oesd", "flop->river", "8 outs"), ("gutshot", "flop->turn", "4 outs"),
    ("flush_draw_oesd", "flop->river", "15 outs"),
])
def test_lookup_draw_display_carries_outs_label(tools, draw, street, label):
    env = tools.call("lookup_draw", {"draw": draw, "street": street})
    assert env["ok"] and env["display"]["outs_label"] == label and env["display"]["outs"] == label.split()[0]


def test_harness_has_main_guard_and_runs_as_module():
    src = (ROOT / "src" / "poker_assistant" / "evalkit" / "harness.py").read_text()
    assert 'if __name__ == "__main__":' in src and "sys.exit(main())" in src
    r = subprocess.run([sys.executable, "-m", "poker_assistant.evalkit.harness", "--help"], capture_output=True, text=True,
                       cwd=ROOT, env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"}, timeout=60)
    assert r.returncode == 0 and "--mode" in r.stdout and "--approve-live" in r.stdout
