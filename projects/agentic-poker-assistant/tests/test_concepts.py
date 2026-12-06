import re

import pytest
import yaml

from poker_assistant.tools.registry import DEFAULT_CONCEPTS_FILE

PRD_CONCEPTS = ["position", "pot odds", "required equity", "implied odds", "reverse implied odds", "outs", "equity",
                "continuation bet", "value bet", "fold equity", "three bet", "minimum defense frequency", "blockers",
                "range", "stack-to-pot", "set mining", "domination", "pot control", "bankroll", "tilt"]


@pytest.fixture(scope="module")
def concepts():
    return yaml.safe_load(DEFAULT_CONCEPTS_FILE.read_text(encoding="utf-8"))


def test_at_least_20_concepts_with_all_fields_and_unique_ids(concepts):
    assert len(concepts) >= 20
    assert len({c["id"] for c in concepts}) == len(concepts)
    for c in concepts:
        assert set(c) == {"id", "name", "definition", "when_it_matters"}
        assert all(isinstance(v, str) and len(v) > (3 if k == "name" else 20) for k, v in c.items() if k != "id")


def test_no_digit_anywhere_in_concept_text(concepts):
    """Concept notes must never be a source of numbers (D2): no digit in any field, id included."""
    for c in concepts:
        for field, text in c.items():
            assert not re.search(r"\d", text), (c["id"], field)
    assert not re.search(r"\d", "".join(l for l in DEFAULT_CONCEPTS_FILE.read_text(encoding="utf-8").splitlines()
                                        if not l.startswith("#")))


def test_covers_the_20_concepts_of_prd_4_1_6(concepts):
    haystack = [(c["id"] + " " + c["name"]).lower().replace("_", " ") for c in concepts]
    for want in PRD_CONCEPTS:
        assert any(want in h for h in haystack), want


def test_concept_note_lookup_by_id_and_name(tools, concepts):
    by_id = tools.call("concept_note", {"name": "pot_odds"})
    by_name = tools.call("concept_note", {"name": "Pot odds"})
    assert by_id["ok"] and by_id["source"] == "concept:pot_odds" and by_id["result"] == by_name["result"]
    assert by_id["display"]["definition"] == next(c for c in concepts if c["id"] == "pot_odds")["definition"]
    for c in concepts:
        env = tools.call("concept_note", {"name": c["id"]})
        assert env["ok"] and env["source"] == f"concept:{c['id']}"
        assert tools.call("concept_note", {"name": c["name"]})["result"]["id"] == c["id"]


def test_concept_note_not_found_lists_ids_and_blank_is_invalid(tools, concepts):
    miss = tools.call("concept_note", {"name": "gto wizardry"})
    assert miss["ok"] is False and miss["error"] == "not_found" and len(miss["available"]) == len(concepts)
    assert tools.call("concept_note", {"name": "  "})["error"] == "invalid_input"
