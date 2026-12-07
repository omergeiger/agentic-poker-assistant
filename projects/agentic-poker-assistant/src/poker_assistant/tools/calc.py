"""Deterministic calculators (FR-5). Exact arithmetic with `fractions.Fraction`, converted to float at the end.

Every calculator echoes its derived intermediates (pot_after_bet, total_pot, unseen, ...) in `result` and
`display` so a number the model quotes while explaining the arithmetic exists in a tool result (D2, ADR-9).
"""
from __future__ import annotations

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from math import comb, sqrt
from pathlib import Path

from ..cards import CardError, class_cards, count_combos, is_class_text, normalize_hand, parse_cards
from ..render import fmt_dec, fmt_int, fmt_num, fmt_pct, fmt_ratio
from ..table_spec import POSITIONS
from .envelope import ToolInternal, ToolInvalidInput, ok, to_fraction, to_int, tool_source
from .tables import OPENING_LABEL, TableStore

RANGE_MC_SEED = 20260101
RANGE_MC_TRIALS = 200_000
CLASS_HH_PARTS = 4
DECK_SIZE = "52"
# 6-max 100bb baseline blinds, returned by the pot-odds tools so quoting them traces to a tool result (A12b)
BLINDS = {"sb": "0.5bb", "bb": "1bb", "pot_preflop": "1.5bb"}


def pot_odds(pot: object, bet: object) -> dict:
    p = to_fraction(pot, "pot", positive=True)
    b = to_fraction(bet, "bet", positive=True)
    after_bet, total = p + b, p + 2 * b
    ratio, required, mdf, bluff = after_bet / b, b / total, p / after_bet, b / after_bet
    result = {"pot": float(p), "bet": float(b), "pot_odds_ratio": float(ratio), "required_equity": float(required),
              "mdf": float(mdf), "bluff_breakeven": float(bluff), "pot_after_bet": float(after_bet),
              "total_pot_after_call": float(total)}
    display = {"pot": fmt_num(p), "bet": fmt_num(b), "pot_odds_ratio": fmt_ratio(ratio),
               "required_equity": fmt_pct(required),
               "required_equity_label": f"required equity {fmt_pct(required)}",
               "pot_odds_label": f"pot odds {fmt_ratio(ratio)}", "mdf": fmt_pct(mdf), "bluff_breakeven": fmt_pct(bluff),
               "pot_after_bet": fmt_num(after_bet), "total_pot_after_call": fmt_num(total), "blinds": dict(BLINDS)}
    return ok("pot_odds", {"pot": fmt_num(p), "bet": fmt_num(b)}, tool_source("pot_odds", pot=fmt_num(p), bet=fmt_num(b)),
              display, result=result)


def required_equity(pot_after_bet: object, call: object) -> dict:
    pab = to_fraction(pot_after_bet, "pot_after_bet", positive=True)
    c = to_fraction(call, "call", positive=True)
    total = pab + c
    req = c / total
    result = {"pot_after_bet": float(pab), "call": float(c), "total_pot": float(total), "required_equity": float(req)}
    display = {"pot_after_bet": fmt_num(pab), "call": fmt_num(c), "total_pot": fmt_num(total),
               "required_equity": fmt_pct(req),
               "pot_note": f"pot before your call {fmt_num(pab)}, your call {fmt_num(c)}, pot after your call {fmt_num(total)}",
               "blinds": dict(BLINDS)}
    return ok("required_equity", {"pot_after_bet": fmt_num(pab), "call": fmt_num(c)},
              tool_source("required_equity", pot_after_bet=fmt_num(pab), call=fmt_num(c)), display, result=result)


def ev_call(equity: object, pot_after_bet: object, call: object) -> dict:
    eq = to_fraction(equity, "equity", minimum=Fraction(0), maximum=Fraction(1))
    pab = to_fraction(pot_after_bet, "pot_after_bet", positive=True)
    c = to_fraction(call, "call", positive=True)
    win_part, lose_part = eq * pab, (1 - eq) * c
    ev = win_part - lose_part
    result = {"equity": float(eq), "pot_after_bet": float(pab), "call": float(c), "win_part": float(win_part),
              "lose_part": float(lose_part), "ev": float(ev)}
    display = {"equity": fmt_pct(eq), "pot_after_bet": fmt_num(pab), "call": fmt_num(c),
               "win_part": fmt_num(win_part), "lose_part": fmt_num(lose_part), "ev": fmt_num(ev),
               "blinds": dict(BLINDS)}
    return ok("ev_call", {"equity": fmt_num(eq, 6), "pot_after_bet": fmt_num(pab), "call": fmt_num(c)},
              tool_source("ev_call", equity=fmt_num(eq, 6), pot_after_bet=fmt_num(pab), call=fmt_num(c)),
              display, result=result)


def spr(effective_stack: object, pot: object) -> dict:
    s = to_fraction(effective_stack, "effective_stack", positive=True)
    p = to_fraction(pot, "pot", positive=True)
    value = s / p
    result = {"effective_stack": float(s), "pot": float(p), "spr": float(value)}
    display = {"effective_stack": fmt_num(s), "pot": fmt_num(p), "spr": fmt_dec(value, 1)}
    return ok("spr", {"effective_stack": fmt_num(s), "pot": fmt_num(p)},
              tool_source("spr", effective_stack=fmt_num(s), pot=fmt_num(p)), display, result=result)


def combos(hand_class: str, dead_cards: object = None) -> dict:
    try:
        hand = normalize_hand(hand_class, allow_rank_pair=True)
        dead = parse_cards(dead_cards, allow_empty=True)
    except CardError as e:
        raise ToolInvalidInput(str(e)) from None
    counts = count_combos(hand, dead)
    if counts["total_combos"] <= 0:
        raise ToolInvalidInput("too many dead cards")
    prob = Fraction(counts["combos"], counts["total_combos"])
    result = dict(counts, probability=float(prob))
    display = {"hand": hand, "combos": fmt_int(counts["combos"]), "total_combos": fmt_int(counts["total_combos"]),
               "probability": fmt_pct(prob), "deck_size": DECK_SIZE}
    if counts["suited_combos"] is not None:
        display["suited_combos"] = fmt_int(counts["suited_combos"])
        display["offsuit_combos"] = fmt_int(counts["offsuit_combos"])
    return ok("combos", {"hand_class": hand, "dead_cards": dead},
              tool_source("combos", hand_class=hand, dead_cards="".join(dead)), display, result=result)


def draw_prob(outs: object, cards_seen: object, cards_to_come: object) -> dict:
    seen = to_int(cards_seen, "cards_seen", 2, 50)
    unseen = 52 - seen
    k = to_int(cards_to_come, "cards_to_come", 1, min(5, unseen))
    n = to_int(outs, "outs", 1, unseen)
    miss = Fraction(comb(unseen - n, k), comb(unseen, k))
    prob = 1 - miss
    result = {"outs": n, "cards_seen": seen, "unseen": unseen, "cards_to_come": k, "probability": float(prob)}
    display = {"outs": str(n), "cards_seen": str(seen), "unseen": str(unseen), "cards_to_come": str(k),
               "probability": fmt_pct(prob), "deck_size": DECK_SIZE}
    return ok("draw_prob", {"outs": n, "cards_seen": seen, "cards_to_come": k},
              tool_source("draw_prob", outs=n, cards_seen=seen, cards_to_come=k), display, result=result)


# ---- equity_core based tools ---------------------------------------------------------------------

def _run_native(binary: Path, args: list[str], timeout: float) -> dict:
    if not Path(binary).is_file():
        raise ToolInternal(f"equity_core is not built at {binary}; run scripts/build_native.py")
    try:
        proc = subprocess.run([str(binary), *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ToolInternal(f"equity_core timed out after {timeout:g} s") from None
    if proc.returncode != 0:
        raise ToolInvalidInput(f"equity_core rejected the input: {proc.stderr.strip() or 'bad arguments'}")
    return json.loads(proc.stdout)


def _board(board: object) -> list[str]:
    try:
        cards = parse_cards(board, allow_empty=True)
    except CardError as e:
        raise ToolInvalidInput(str(e)) from None
    if len(cards) not in (0, 3, 4, 5):
        raise ToolInvalidInput("board must be empty (preflop) or have 3, 4 or 5 cards")
    return cards


def _specific(text: object, name: str, count: int = 2) -> list[str]:
    try:
        cards = parse_cards(text)
    except CardError as e:
        raise ToolInvalidInput(f"{name}: {e}") from None
    if len(cards) != count:
        raise ToolInvalidInput(f"{name} must be exactly {count} cards, e.g. AsKh")
    return cards


def _outcome_display(w: int, t: int, lo: int, total: int) -> tuple[dict, dict]:
    eq = Fraction(2 * w + t, 2 * total)
    result = {"win": w / total, "tie": t / total, "lose": lo / total, "equity": float(eq)}
    display = {"win": fmt_pct(Fraction(w, total)), "tie": fmt_pct(Fraction(t, total)),
               "lose": fmt_pct(Fraction(lo, total)), "equity": fmt_pct(eq)}
    return result, display


def hand_vs_hand(hero: str, villain: str, board: object = None, *, binary: Path, timeout: float = 30.0) -> dict:
    """Exact equity. Specific cards (`AsKh` vs `QcQd`, any board) or, preflop only, two hand classes
    (`AKo` vs `QQ`, suit-averaged over every non-conflicting suit pairing like the matchup table)."""
    b = _board(board)
    if is_class_text(hero) or is_class_text(villain):
        if not (is_class_text(hero) and is_class_text(villain)):
            raise ToolInvalidInput("give both hands as classes (AKo, QQ) or both as specific cards (AsKh)")
        if b:
            raise ToolInvalidInput("class-vs-class equity is preflop only; give specific cards to use a board")
        try:
            a, v = normalize_hand(hero), normalize_hand(villain)
        except CardError as e:
            raise ToolInvalidInput(str(e)) from None
        with ThreadPoolExecutor(max_workers=CLASS_HH_PARTS) as pool:
            parts = list(pool.map(lambda i: _run_native(binary, ["class_hh", a, v, str(i), str(CLASS_HH_PARTS)], timeout),
                                  range(CLASS_HH_PARTS)))
        w, t, lo = (sum(p[k] for p in parts) for k in ("win", "tie", "lose"))
        pairs = sum(p["pairs"] for p in parts)
        total = w + t + lo
        result, display = _outcome_display(w, t, lo, total)
        result.update({"boards": total, "suit_pairs": pairs, "method": "exact_suit_averaged"})
        display.update({"hero": a, "villain": v, "boards": fmt_int(total), "suit_pairs": fmt_int(pairs)})
        return ok("hand_vs_hand", {"hero": a, "villain": v, "board": []}, tool_source("hand_vs_hand", hero=a, villain=v, board=""),
                  display, result=result)
    h, v = _specific(hero, "hero"), _specific(villain, "villain")
    if len(set(h + v + b)) != len(h + v + b):
        raise ToolInvalidInput("a card appears more than once among hero, villain and board")
    out = _run_native(binary, ["hvh", *h, *v, *b], timeout)
    total = out["boards"]
    result, display = _outcome_display(out["win"], out["tie"], out["lose"], total)
    result.update({"boards": total, "method": "exact"})
    display.update({"hero": "".join(h), "villain": "".join(v), "board": " ".join(b) or "none (preflop)",
                    "boards": fmt_int(total)})
    return ok("hand_vs_hand", {"hero": h, "villain": v, "board": b},
              tool_source("hand_vs_hand", hero="".join(h), villain="".join(v), board="".join(b)), display, result=result)


def hand_vs_range(hero: str, position: str, board: object = None, *, binary: Path, store: TableStore,
                  timeout: float = 30.0) -> dict:
    """Hero's specific cards against the baseline open range of `position` (each combo weighted equally).
    Board of 3-5 cards: exact enumeration; preflop: fixed-seed Monte Carlo (seed 20260101, 200,000 trials)."""
    pos = str(position).strip().upper()
    if pos not in POSITIONS:
        raise ToolInvalidInput(f"position {position!r} is not valid; use one of {POSITIONS}")
    h = _specific(hero, "hero")
    b = _board(board)
    if len(set(h + b)) != len(h + b):
        raise ToolInvalidInput("a card appears more than once among hero and board")
    classes = [r["hand"] for r in store.rows("opening_ranges") if r["position"] == pos and r["action"] == "open"]
    villains = [c for cls in classes for pair in [class_cards(cls)] for c in pair]
    args = ["hvr", str(RANGE_MC_SEED), str(RANGE_MC_TRIALS), *h, str(len(b)), *b, str(len(villains)),
            *[card for pair in villains for card in pair]]
    out = _run_native(binary, args, timeout)
    w, t, lo = out["win"], out["tie"], out["lose"]
    total = w + t + lo
    result, display = _outcome_display(w, t, lo, total)
    result.update({"method": out["method"], "range_hands": len(classes), "range_combos_possible": out["combos"],
                   "range_label": OPENING_LABEL})
    display.update({"hero": "".join(h), "position": pos, "board": " ".join(b) or "none (preflop)",
                    "range_label": OPENING_LABEL, "range_hands": fmt_int(len(classes)),
                    "range_combos_possible": fmt_int(out["combos"]), "method": out["method"]})
    if out["method"] == "exact":
        result["boards"] = out["boards"]
        display["boards"] = fmt_int(out["boards"])
    else:
        eq = Fraction(2 * w + t, 2 * total)
        std = sqrt(float(eq) * (1 - float(eq)) / total)
        result.update({"trials": out["trials"], "seed": RANGE_MC_SEED, "std_error": std})
        display.update({"trials": fmt_int(out["trials"]), "std_error": fmt_pct(std)})
    return ok("hand_vs_range", {"hero": h, "position": pos, "board": b},
              tool_source("hand_vs_range", hero="".join(h), position=pos, board="".join(b)), display, result=result)


