"""equity_core: hand evaluation, enumeration, Monte Carlo determinism, agreement with the expert's evaluator."""
import subprocess

import pytest

from poker_assistant.native_build import build_native, run_native


@pytest.mark.parametrize("cards,category", [
    ("As Ks Qs Js Ts 2c 3d", "straight_flush"),
    ("Ah 2h 3h 4h 5h 9c Kd", "straight_flush"),   # steel wheel
    ("2c 2d 2h 2s 9c 9d Kc", "quads"),
    ("Ac Ad Ah Kc Kd 2h 3s", "full_house"),
    ("Ac Ad Ah Kc Kd Kh 2s", "full_house"),       # two trips
    ("As Ks 9s 5s 2s Jd Th", "flush"),
    ("Ah 2d 3c 4s 5h 9d Kc", "straight"),         # wheel
    ("9c Td Jh Qs Kc 2d 2h", "straight"),
    ("7c 7d 7h Ac Kd 2s 4c", "trips"),
    ("Ac Ad Kc Kd Qc Qd 2h", "two_pair"),
    ("Ac Ad 5c 7d 9h Js 2s", "pair"),
    ("Ac Kd 5c 7d 9h Js 2s", "high_card"),
])
def test_eval7_known_categories(native_bin, cards, category):
    assert run_native(native_bin, "eval7", *cards.split())["category"] == category


def test_eval7_ordering_and_ties(native_bin):
    def score(cards):
        return run_native(native_bin, "eval7", *cards.split())["score"]
    assert score("As Ks Qs Js Ts 2c 3d") > score("Ah 2h 3h 4h 5h 9c Kd")          # royal beats wheel straight flush
    assert score("Ah 2d 3c 4s 5h 9d Kc") < score("9c Td Jh Qs Kc 2d 2h")          # wheel loses to a higher straight
    # AA KK QQ 2 plays AA KK + best kicker Q: identical to AA KK 22 Q
    assert score("Ac Ad Kc Kd Qc Qd 2h") == score("Ah As Kh Ks 2c 2d Qs")
    assert score("2c 2d 2h 2s Ac Kd 3c") < score("3c 3d 3h 3s 2c 4d 5c")          # quads rank order


def test_hvh_complete_board_decides(native_bin):
    win = run_native(native_bin, "hvh", "As", "Ah", "Ks", "Kh", "2c", "7d", "9h", "Jc", "3s")
    assert (win["boards"], win["win"], win["tie"], win["lose"]) == (1, 1, 0, 0)
    tie = run_native(native_bin, "hvh", "2c", "3d", "4c", "5d", "As", "Ks", "Qs", "Js", "Ts")  # royal on board
    assert (tie["tie"], tie["win"], tie["lose"]) == (1, 0, 0)


@pytest.mark.parametrize("board,boards", [([], 1_712_304), (["2c", "7d", "9h"], 990), (["2c", "7d", "9h", "Jc"], 44)])
def test_hvh_board_counts(native_bin, board, boards):
    r = run_native(native_bin, "hvh", "As", "Ah", "Kd", "Kc", *board)
    assert r["boards"] == boards and r["win"] + r["tie"] + r["lose"] == boards


def test_hvh_rejects_duplicate_card(native_bin):
    with pytest.raises(RuntimeError):
        run_native(native_bin, "hvh", "As", "Ah", "As", "Kc")


def test_hvh_agrees_with_expert_evaluator(native_bin, expert_bin):
    mine = run_native(native_bin, "hvh", "As", "Kd", "Qh", "Qc")
    out = subprocess.run([str(expert_bin), "headsup", "AsKd", "QhQc"], capture_output=True, text=True, check=True).stdout
    t = out.split()
    n = mine["boards"]
    assert abs(float(t[2]) - mine["win"] / n) < 1e-6
    assert abs(float(t[4]) - mine["tie"] / n) < 1e-6
    assert abs(float(t[6]) - mine["lose"] / n) < 1e-6


def test_class_hh_parts_sum_to_whole_and_match_expert(native_bin, expert_bin):
    whole = run_native(native_bin, "class_hh", "22", "AKs")
    parts = [run_native(native_bin, "class_hh", "22", "AKs", p, 5) for p in range(5)]
    assert whole["pairs"] == 24 == sum(p["pairs"] for p in parts)  # 6 suit pairs of 22 x 4 suits of AKs, no shared ranks
    for k in ("win", "tie", "lose"):
        assert whole[k] == sum(p[k] for p in parts)
    out = subprocess.run([str(expert_bin), "hh_class", "AKs", "22"], capture_output=True, text=True, check=True).stdout.split()
    n = whole["win"] + whole["tie"] + whole["lose"]
    expert_eq_a = float(out[-1])  # equity of AKs
    assert abs(expert_eq_a - (whole["lose"] + whole["tie"] / 2) / n) < 1e-6


def test_cats7_partitions_sum_to_known_counts(native_bin):
    parts = [run_native(native_bin, "cats7", p, 52) for p in range(52)]
    total = {k: sum(p[k] for p in parts) for k in parts[0]}
    assert total["straight_flush"] == 41584 and total["quads"] == 224848
    assert sum(total.values()) == 133_784_560


def test_rand_class_is_deterministic_and_plausible(native_bin):
    a = run_native(native_bin, "rand_class", "AA", 200_000, 99)
    b = run_native(native_bin, "rand_class", "AA", 200_000, 99)
    c = run_native(native_bin, "rand_class", "AA", 200_000, 100)
    assert a == b and a != c
    assert abs((a["win"] + a["tie"] / 2) / a["trials"] - 0.852) < 0.005


def test_build_native_reports_compile_failure(tmp_path):
    bad = tmp_path / "bad.c"
    bad.write_text("int main( {")
    with pytest.raises(RuntimeError):
        build_native(src=bad, out=tmp_path / "bad_bin")
