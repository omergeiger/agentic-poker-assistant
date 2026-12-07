"""router.plan: allowed tools per query type (FR-23, FR-24)."""
import pytest

from poker_assistant import router
from poker_assistant.tools import ToolRegistry


def test_helpers_always_allowed_and_all_names_real(tools):
    real = set(tools.names())
    for qt in router.QUERY_TYPES:
        p = router.plan(qt)
        assert set(p.allowed_tools) <= real
        assert {"note_preference", "update_hand_state"} <= set(p.allowed_tools)


def test_per_type_sets():
    assert "concept_note" not in router.plan("situation").allowed_tools
    assert router.plan("concept").allowed_tools[0] == "concept_note"
    assert router.plan("ranges").allowed_tools[:3] == ["concept_note", "lookup_opening_range", "lookup_combos"]
    assert "hand_vs_range" not in router.plan("ranges").allowed_tools
    assert "pot_odds" in router.plan("statistics").allowed_tools


def test_unknown_type_rejected():
    with pytest.raises(ValueError):
        router.plan("poetry")
