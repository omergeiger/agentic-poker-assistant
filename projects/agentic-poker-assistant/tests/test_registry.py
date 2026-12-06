"""Registry contract: envelope shape, definitions, no exception escapes a call, no model literal."""
import json
from pathlib import Path

import pytest

EXPECTED_TOOLS = {
    "lookup_preflop_vs_random", "lookup_headsup_matchup", "lookup_hand_category", "lookup_draw",
    "lookup_outs_to_equity", "lookup_pot_odds", "lookup_opening_range", "lookup_combos", "pot_odds",
    "required_equity", "ev_call", "spr", "combos", "draw_prob", "hand_vs_hand", "hand_vs_range", "concept_note",
    "note_preference", "update_hand_state",
}
SAMPLE_CALLS = {
    "lookup_preflop_vs_random": {"hand": "AKs"}, "lookup_headsup_matchup": {"hand_a": "AKo", "hand_b": "QQ"},
    "lookup_hand_category": {"context": "7card", "category": "flush"}, "lookup_draw": {"draw": "oesd", "street": "flop->turn"},
    "lookup_outs_to_equity": {"outs": 4, "street": "turn->river"}, "lookup_pot_odds": {"bet_fraction": 0.75},
    "lookup_opening_range": {"position": "CO"}, "lookup_combos": {"hand": "KQs"}, "pot_odds": {"pot": 60, "bet": 30},
    "required_equity": {"pot_after_bet": 90, "call": 30}, "ev_call": {"equity": 0.3, "pot_after_bet": 90, "call": 30},
    "spr": {"effective_stack": 90, "pot": 12}, "combos": {"hand_class": "QQ", "dead_cards": "Qh"},
    "draw_prob": {"outs": 8, "cards_seen": 6, "cards_to_come": 1},
    "hand_vs_hand": {"hero": "AsKs", "villain": "QhQd", "board": "2s 7s 9c Td 3h"},
    "hand_vs_range": {"hero": "AsKs", "position": "BTN", "board": "2s 7s 9c Td 3h"},
    "concept_note": {"name": "spr"}, "note_preference": {"key": "game", "value": "NL50"},
    "update_hand_state": {"position": "BTN"},
}


def test_registry_has_exactly_the_designed_tools(tools):
    assert set(tools.names()) == EXPECTED_TOOLS == set(SAMPLE_CALLS)


def test_definitions_are_valid_anthropic_tool_specs(tools):
    defs = tools.definitions()
    assert len(defs) == len(EXPECTED_TOOLS)
    for d in defs:
        assert set(d) == {"name", "description", "input_schema"}
        assert d["description"] and d["input_schema"]["type"] == "object" and "properties" in d["input_schema"]
        assert set(d["input_schema"]["required"]) <= set(d["input_schema"]["properties"])
        json.dumps(d)
    assert [d["name"] for d in tools.definitions(["pot_odds", "spr"])] == ["pot_odds", "spr"]
    assert tools.definitions([]) == []
    assert not any("outs_count" in n for n in tools.names()), "no free-form out-counting tool (PRD 4.1.4)"


@pytest.mark.parametrize("name", sorted(EXPECTED_TOOLS))
def test_every_tool_returns_a_json_serializable_envelope(tools, name):
    env = tools.call(name, SAMPLE_CALLS[name])
    assert env["ok"] is True, env
    assert set(env) >= {"ok", "tool", "inputs", "source", "display"} and env["tool"] == name
    assert ("rows" in env) != ("result" in env)
    assert env["source"].split(":")[0] in {"table", "tool", "concept"}
    json.dumps(env)


def test_schema_properties_match_function_arguments(tools):
    import inspect
    for name in tools.names():
        spec = tools._specs[name]
        params = set(inspect.signature(spec.func).parameters)
        assert set(spec.input_schema["properties"]) == params, name


def test_every_error_is_structured(tools):
    env = tools.call("no_such_tool", {"x": 1})
    assert env["ok"] is False and env["error"] == "not_found" and "pot_odds" in env["available"]
    for bad in ({"pot": 100}, "text", {"pot": 100, "bet": 5, "x": 1}):
        out = tools.call("pot_odds", bad)
        assert out["ok"] is False and out["error"] == "invalid_input" and set(out) >= {"tool", "message", "inputs"}
        json.dumps(out)
    assert tools.call("pot_odds", None)["error"] == "invalid_input"


def test_unexpected_exception_becomes_internal_error(tools, monkeypatch):
    from poker_assistant.tools import calc
    monkeypatch.setitem(tools._specs, "spr", tools._specs["spr"].__class__(
        "spr", "x", tools._specs["spr"].input_schema, lambda effective_stack, pot: 1 / 0))
    out = tools.call("spr", {"effective_stack": 1, "pot": 1})
    assert out["ok"] is False and out["error"] == "internal" and "ZeroDivisionError" in out["message"]
    assert calc.spr(1, 1)["ok"]


def test_missing_table_directory_is_a_structured_error(tmp_path):
    from poker_assistant.tools import ToolRegistry
    out = ToolRegistry(tables_dir=tmp_path).call("lookup_draw", {"draw": "oesd", "street": "flop->turn"})
    assert out["ok"] is False and out["error"] == "invalid_input" and "generate_tables" in out["message"]


def test_display_strings_follow_the_rounding_rule(tools):
    """AA = 0.45% and the 5-card flush = 0.20% (two decimals below 1%), flush draw = 35.0% (one decimal)."""
    assert tools.call("lookup_combos", {"hand": "AA"})["display"]["probability"] == "0.45%"
    assert tools.call("lookup_hand_category", {"context": "5card", "category": "flush"})["display"]["probability"] == "0.20%"
    assert tools.call("lookup_draw", {"draw": "flush_draw", "street": "flop->river"})["display"]["probability"] == "35.0%"


def test_no_tool_source_module_contains_a_model_literal():
    root = Path(__file__).resolve().parent.parent / "src"
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "claude-" not in text, f
