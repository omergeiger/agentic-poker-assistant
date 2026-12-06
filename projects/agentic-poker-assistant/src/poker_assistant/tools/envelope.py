"""Tool result envelope (DESIGN 4.2) and the error types tools raise.

Success: {"ok": true, "tool", "inputs", "source", "rows" | "result", "display"}.
Failure: {"ok": false, "error": "not_found|invalid_input|internal", "message", "inputs", ...}.
`display` holds ready-to-copy strings already rounded by render.py; for multi-row lookups it is
{"rows": [dict, ...]} aligned with `rows`.
"""
from __future__ import annotations

import re
from fractions import Fraction

from ..render import fmt_num


class ToolInvalidInput(ValueError):
    """The arguments are malformed or out of range."""


class ToolNotFound(LookupError):
    """The arguments are valid but no table row matches; `available` lists what does exist."""

    def __init__(self, message: str, available: list | None = None):
        super().__init__(message)
        self.available = available


class ToolInternal(RuntimeError):
    """The tool could not run (helper missing, subprocess failure or timeout)."""


def ok(tool: str, inputs: dict, source: str, display: dict, *, rows: list | None = None, result: dict | None = None) -> dict:
    env: dict = {"ok": True, "tool": tool, "inputs": inputs, "source": source}
    if rows is not None:
        env["rows"] = rows
    if result is not None:
        env["result"] = result
    env["display"] = display
    return env


def fail(tool: str, code: str, message: str, inputs: dict, available: list | None = None) -> dict:
    env = {"ok": False, "tool": tool, "error": code, "message": message, "inputs": inputs}
    if available is not None:
        env["available"] = available
    return env


def tool_source(name: str, **args: object) -> str:
    """`tool:<name>(k=v,...)` per FR-8; Fractions render as plain numbers, lists are concatenated."""
    parts = []
    for k, v in args.items():
        if isinstance(v, Fraction):
            v = fmt_num(v, 6)
        elif isinstance(v, (list, tuple)):
            v = "".join(v)
        parts.append(f"{k}={v}")
    return f"tool:{name}({','.join(parts)})"


_NUMBER = re.compile(r"-?\d+(\.\d+)?")


def to_fraction(value: object, name: str, *, minimum: Fraction | None = None, maximum: Fraction | None = None,
                positive: bool = False) -> Fraction:
    """Exact number from int, float or a plain decimal string; rejects bool, nan, inf, odd text."""
    if isinstance(value, bool) or value is None:
        raise ToolInvalidInput(f"{name} must be a number")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            raise ToolInvalidInput(f"{name} must be a finite number")
        f = Fraction(repr(value)) if isinstance(value, float) else Fraction(value)
    elif isinstance(value, str) and _NUMBER.fullmatch(value.strip()):
        f = Fraction(value.strip())
    else:
        raise ToolInvalidInput(f"{name} must be a number, got {value!r}")
    if positive and f <= 0:
        raise ToolInvalidInput(f"{name} must be greater than 0")
    if minimum is not None and f < minimum:
        raise ToolInvalidInput(f"{name} must be at least {fmt_num(minimum)}")
    if maximum is not None and f > maximum:
        raise ToolInvalidInput(f"{name} must be at most {fmt_num(maximum)}")
    return f


def to_int(value: object, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or value is None:
        raise ToolInvalidInput(f"{name} must be a whole number")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
        value = int(value.strip())
    if not isinstance(value, int):
        raise ToolInvalidInput(f"{name} must be a whole number, got {value!r}")
    if not minimum <= value <= maximum:
        raise ToolInvalidInput(f"{name} must be between {minimum} and {maximum}")
    return value
