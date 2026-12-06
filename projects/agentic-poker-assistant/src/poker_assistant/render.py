"""Display rendering under the rounding rule (DESIGN 4.8 precision rule, PRD 4.1.8).

Percentages: 1 decimal, except values below 1% which use 2 decimals (AA = 0.45%, 5-card flush = 0.20%).
Ratios: 1 decimal ("3.0:1"). Counts: integers with a thousands separator ("1,326"). Rounding is half-up on the
exact decimal value, never binary float rounding.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction


def to_decimal(x: object) -> Decimal:
    if isinstance(x, Decimal):
        return x
    if isinstance(x, Fraction):
        with localcontext() as ctx:
            ctx.prec = 60
            return Decimal(x.numerator) / Decimal(x.denominator)
    if isinstance(x, bool):
        raise TypeError("bool is not a number")
    if isinstance(x, int):
        return Decimal(x)
    if isinstance(x, float):
        return Decimal(repr(x))
    return Decimal(str(x))


def _quantize(d: Decimal, places: int) -> Decimal:
    return d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def fmt_dec(x: object, places: int) -> str:
    """Fixed number of decimals, half-up."""
    return format(_quantize(to_decimal(x), places), "f")


def fmt_num(x: object, places: int = 2) -> str:
    """Up to `places` decimals with trailing zeros removed (chips, bb amounts: 150, 3.5, 22.25)."""
    q = _quantize(to_decimal(x), places)
    text = format(q, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text if text not in ("-0", "") else "0"


def fmt_int(n: int) -> str:
    return f"{int(n):,}"


def fmt_pct(fraction: object) -> str:
    """A probability given as a fraction in [0, 1] -> '35.0%' (one decimal), or '0.45%' (two decimals) below 1%."""
    value = to_decimal(fraction) * 100
    places = 2 if abs(value) < 1 else 1
    return f"{_quantize(value, places)}%"


def fmt_pp(points: object) -> str:
    """A difference in percentage points, signed, always 2 decimals as in PRD 4.1.1 ('+1.03 pp', '-1.60 pp')."""
    q = _quantize(to_decimal(points), 2)
    sign = "+" if q > 0 else ""
    return f"{sign}{q} pp"


def fmt_ratio(x: object) -> str:
    """Pot-odds ratio (pot + bet) : call -> '3.0:1'."""
    return f"{_quantize(to_decimal(x), 1)}:1"
