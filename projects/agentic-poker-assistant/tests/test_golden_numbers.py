"""G-T5: every golden-set required number that names a table (or a calculator) agrees with the generated tables."""
import csv
import re
from pathlib import Path

import pytest
import yaml

from poker_assistant.table_spec import DEFAULT_TABLES_DIR, KEY_COLUMNS, TABLE_ORDER, row_key

GOLDEN = Path(__file__).resolve().parent.parent / "eval" / "golden_set.yaml"


def load_table(name):
    with (DEFAULT_TABLES_DIR / f"{name}.csv").open(newline="", encoding="utf-8") as fh:
        return {row_key(name, r): r for r in csv.DictReader(fh)}


def numeric_candidates(row, key_cols):
    """Every numeric cell as stored and as a percentage (x100)."""
    out = []
    for col, cell in row.items():
        if col in key_cols or cell == "":
            continue
        try:
            v = float(cell)
        except ValueError:
            continue
        out += [v, v * 100]
    return out


def resolve_rows(item, source_table):
    """Rows named by `table:<name>#<key>` tags in the expected answer, plus tool tags that map onto a table row."""
    answer = item["expected_answer"]
    keys = [k for t, k in re.findall(r"table:(\w+)#([^`\s]+)", answer) if t == source_table]
    m = re.search(r"tool:combos\(hand_class=(\w+),dead_cards=(\w+)\)", answer)
    if source_table == "combos" and m and not keys:
        hand, dead = m.groups()
        keys = [f"{hand}|{'none' if dead == 'none' else 'held_' + dead[0]}"]
    return keys


def calculator_value(item):
    """Exact calculator results (percent) for pot_odds / required_equity tool tags."""
    answer = item["expected_answer"]
    m = re.search(r"tool:required_equity\(pot_after_bet=([\d.]+),\s*call=([\d.]+)\)", answer)
    if m:
        pot, call = map(float, m.groups())
        return 100 * call / (pot + call)
    m = re.search(r"tool:pot_odds\(pot=([\d.]+),\s*bet=([\d.]+)\)", answer)
    if m:
        pot, bet = map(float, m.groups())
        return 100 * bet / (pot + 2 * bet)
    return None


def entries():
    golden = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    for item in golden:
        for rn in item.get("required_numbers") or []:
            yield pytest.param(item, rn, id=f"{item['id']}-{rn['source_table']}-{rn['value']}")


@pytest.mark.parametrize("item,rn", list(entries()))
def test_golden_required_number_agrees_with_tables(item, rn):
    src, value, tol = rn["source_table"], float(rn["value"]), float(rn["tolerance"])
    if src in TABLE_ORDER:
        keys = resolve_rows(item, src)
        table = load_table(src)
        if keys:
            cands = [c for k in keys for c in numeric_candidates(table[k], KEY_COLUMNS[src])]
        else:  # table named but only a calculator tag in the answer (SIT-006 pot odds): check the calculator formula
            calc = calculator_value(item)
            assert calc is not None, f"{item['id']}: no row key or calculator tag for {src}"
            cands = [calc]
    else:
        calc = calculator_value(item)
        assert src in ("required_equity", "pot_odds") and calc is not None, f"{item['id']}: unknown source {src}"
        cands = [calc]
    assert any(abs(c - value) <= tol + 1e-9 for c in cands), f"{item['id']} {value} (+-{tol}) not found in {sorted(set(cands))[:12]}"


def test_all_golden_table_entries_are_covered():
    golden = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    n = sum(len(i.get("required_numbers") or []) for i in golden)
    assert n == len(list(entries())) == 21      # 18 name a CSV table, 3 a calculator (required_equity, pot_odds)
