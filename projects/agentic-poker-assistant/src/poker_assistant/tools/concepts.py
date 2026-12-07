"""Curated concept notes (FR-15, PRD 4.1.6) loaded from data/concepts/concepts.yaml. The notes contain no digits,
so the tool can never be a source of unsourced numbers (D2)."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

from .envelope import ToolInvalidInput, ToolNotFound, ok


@lru_cache(maxsize=None)
def load_concepts(path: str) -> tuple[dict, ...]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ToolInvalidInput(f"concepts file {path} is empty or malformed")
    for item in data:
        missing = {"id", "name", "definition", "when_it_matters"} - set(item)
        if missing:
            raise ToolInvalidInput(f"concept {item.get('id')!r} lacks fields {sorted(missing)}")
    return tuple(data)


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


# Spellings a model uses for a concept id (keys already passed through `_key`).
ALIASES = {
    "rule_of_4_and_2": "outs_and_rule_of_four_and_two", "rule_of_2_and_4": "outs_and_rule_of_four_and_two",
    "rule_of_4_2": "outs_and_rule_of_four_and_two", "rule_of_2_4": "outs_and_rule_of_four_and_two",
    "rule_of_4": "outs_and_rule_of_four_and_two", "rule_of_2": "outs_and_rule_of_four_and_two",
    "rule_of_four_and_two": "outs_and_rule_of_four_and_two", "outs": "outs_and_rule_of_four_and_two",
    "mdf": "minimum_defense_frequency", "minimum_defence_frequency": "minimum_defense_frequency",
    "3_bet": "three_bet_four_bet", "4_bet": "three_bet_four_bet", "3bet": "three_bet_four_bet",
    "4bet": "three_bet_four_bet", "three_bet": "three_bet_four_bet", "four_bet": "three_bet_four_bet",
    "c_bet": "continuation_bet", "cbet": "continuation_bet", "set_mine": "set_mining",
    "semi_bluff": "value_bluff_semi_bluff", "semibluff": "value_bluff_semi_bluff", "semi_bluffing": "value_bluff_semi_bluff",
    "bluff": "value_bluff_semi_bluff", "value_bet": "value_bluff_semi_bluff", "value_bluff": "value_bluff_semi_bluff",
    "equity": "equity_realization", "set_mining_implied_odds": "set_mining",
}


def concept_note(concepts_file: Path, name: str) -> dict:
    if not isinstance(name, str) or not name.strip():
        raise ToolInvalidInput("name must be a concept name or id, e.g. pot_odds or 'Pot odds'")
    concepts = load_concepts(str(concepts_file))
    wanted = ALIASES.get(_key(name), _key(name))
    for c in concepts:
        if wanted in (_key(c["id"]), _key(c["name"])):
            result = {"id": c["id"], "name": c["name"], "definition": c["definition"],
                      "when_it_matters": c["when_it_matters"]}
            display = {"name": c["name"], "definition": c["definition"], "when_it_matters": c["when_it_matters"]}
            return ok("concept_note", {"name": name.strip()}, f"concept:{c['id']}", display, result=result)
    raise ToolNotFound(f"no concept note named {name!r}", [c["id"] for c in concepts])
