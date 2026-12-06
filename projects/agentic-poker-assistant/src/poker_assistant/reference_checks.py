"""Reference spot-checks: compare generated tables to independent published or first-principles values.

Reads the machine-readable JSON block of data/tables/REFERENCES.md and the CSVs only.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Callable

from .table_spec import DEFAULT_TABLES_DIR, KEY_COLUMNS, row_key
from .table_validation import load_tables

# Independent exact derivations (math.comb / fractions), recomputed on every run.
DERIVATIONS: dict[str, Callable[[], float]] = {
    "comb_52_7": lambda: math.comb(52, 7),
    "flush5_combos": lambda: 4 * (math.comb(13, 5) - 10),
    "flush5_prob": lambda: 4 * (math.comb(13, 5) - 10) / math.comb(52, 5),
    "flush_draw": lambda: 1 - math.comb(38, 2) / math.comb(47, 2),
    "oesd": lambda: 1 - math.comb(39, 2) / math.comb(47, 2),
    "aa_combos": lambda: math.comb(4, 2),
    "aa_prob": lambda: math.comb(4, 2) / math.comb(52, 2),
    "po_ratio": lambda: float(Fraction(100 + 50, 50)),
    "po_req": lambda: float(Fraction(50, 100 + 2 * 50)),
    "po_mdf": lambda: float(Fraction(100, 100 + 50)),
}


@dataclass
class RefResult:
    ref_id: str
    name: str
    ok: bool
    detail: str


def load_references(path: Path) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8")
    m = re.search(r"```json\s*\n(.*?)\n```", text, re.S)
    if not m:
        raise ValueError(f"no json block found in {path}")
    refs = json.loads(m.group(1))
    if not isinstance(refs, list) or not refs:
        raise ValueError("REFERENCES.md json block must be a non-empty list")
    return refs


def _matches(mode: str, value: float, expected: float, tol: float) -> bool:
    if mode == "abs":
        return abs(value - expected) <= tol + 1e-12
    if mode == "int":
        return int(value) == int(expected) and value == int(value)
    if mode == "sum_int":
        return int(value) == int(expected)
    if mode.startswith("round"):
        return round(value, int(mode[5:])) == expected
    raise ValueError(f"unknown mode {mode}")


def _num(x: float) -> str:
    return str(int(x)) if float(x) == int(x) else f"{x:.6g}"


def check_one(ref: dict, tables: dict) -> RefResult:
    rid, name = str(ref["id"]), ref["name"]
    table, key, col, mode = ref["table"], ref["key"], ref["column"], ref["mode"]
    expected, tol = ref["expected"], float(ref.get("tolerance", 0))
    try:
        rows = tables[table]
        if key.endswith("|*"):
            prefix = key[:-1]
            vals = [float(r[col]) for r in rows if row_key(table, r).startswith(prefix)]
            if not vals:
                return RefResult(rid, name, False, f"no rows with key prefix {prefix!r} in {table}")
            value = sum(vals)
        else:
            match = [r for r in rows if row_key(table, r) == key]
            if len(match) != 1:
                return RefResult(rid, name, False, f"{table}#{key} found {len(match)} times")
            value = float(match[0][col])
    except (KeyError, ValueError) as exc:
        return RefResult(rid, name, False, f"cannot read {table}#{key}.{col}: {exc}")
    ok = _matches(mode, value, expected, tol)
    detail = f"{table}#{key}.{col} = {_num(value)}, expected {_num(expected)} ({mode}{f' tol {tol:g}' if mode == 'abs' else ''})"
    derive = ref.get("derive")
    if derive:
        derived = DERIVATIONS[derive]()
        dok = _matches(mode, derived, expected, tol) and abs(derived - value) <= max(tol, 5e-7 if mode != "int" else 0)
        ok = ok and dok
        detail += f"; independent derivation {_num(derived)} {'agrees' if dok else 'DISAGREES'}"
    return RefResult(rid, name, ok, detail)


def check_references(tables_dir: Path = DEFAULT_TABLES_DIR, refs_path: Path | None = None) -> list[RefResult]:
    refs_path = Path(refs_path) if refs_path else Path(tables_dir) / "REFERENCES.md"
    try:
        refs = load_references(refs_path)
        tables = load_tables(Path(tables_dir))
    except Exception as exc:
        return [RefResult("-", "load", False, f"{type(exc).__name__}: {exc}")]
    return [check_one(r, tables) for r in refs]


def run_reference_check(tables_dir: Path = DEFAULT_TABLES_DIR, refs_path: Path | None = None, out=print) -> int:
    results = check_references(tables_dir, refs_path)
    for r in results:
        out(f"[{'PASS' if r.ok else 'FAIL'}] ref {r.ref_id} {r.name}: {r.detail}")
    ids = {r.ref_id for r in results if r.ok}
    failed = [r for r in results if not r.ok]
    out(f"references: {len(results) - len(failed)}/{len(results)} values pass, {len(ids)} distinct references pass")
    if not failed and len(ids) < 8:
        out("FAIL: fewer than 8 distinct references (spec minimum)")
        return 1
    return 0 if not failed else 1
