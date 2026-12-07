from fractions import Fraction

import pytest

from poker_assistant.render import fmt_dec, fmt_int, fmt_num, fmt_pct, fmt_pp, fmt_ratio


@pytest.mark.parametrize("value,expected", [
    (0.349676, "35.0%"), (0.45 / 100, "0.45%"), (Fraction(6, 1326), "0.45%"), (0.001965, "0.20%"),
    (0.1965 / 100, "0.20%"), (0.25, "25.0%"), (Fraction(2, 3), "66.7%"), (0.0, "0.00%"), (1.0, "100.0%"),
    (0.01, "1.0%"), (0.0099996, "1.00%"), (0.852410, "85.2%"), (0.0425, "4.3%"), (0.04249999, "4.2%"),
    (0.0042, "0.42%"),
])
def test_fmt_pct_rounding_rule(value, expected):
    assert fmt_pct(value) == expected


def test_half_up_not_banker_or_binary():
    assert fmt_pct(0.0005) == "0.05%"
    assert fmt_pct(0.00125) == "0.13%"   # half-up on the exact decimal 0.125
    assert fmt_dec(2.675, 2) == "2.68"   # binary float 2.675 would round down


def test_fmt_ratio_and_int_and_num():
    assert fmt_ratio(3) == "3.0:1"
    assert fmt_ratio(4.030303) == "4.0:1"
    assert fmt_int(1326) == "1,326" and fmt_int(6) == "6" and fmt_int(133784560) == "133,784,560"
    assert fmt_num(Fraction(7, 2)) == "3.5" and fmt_num(150) == "150" and fmt_num(Fraction(1, 3)) == "0.33"
    assert fmt_num(Fraction(-1, 1000)) == "0"


def test_fmt_pp_signed():
    assert fmt_pp(1.03) == "+1.0 pp"
    assert fmt_pp(-4.7) == "-4.7 pp"
    assert fmt_pp(-1.6) == "-1.6 pp"
    assert fmt_pp(-0.255319) == "-0.26 pp"
    assert fmt_pp(0.0) == "0.00 pp"
