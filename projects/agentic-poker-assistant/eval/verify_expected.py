"""Exact calculations behind the golden-set required_numbers (stdlib only). Run: python3 -I verify_expected.py
Independent of the product generator; the Build phase must show the tables agree with these."""
from math import comb
from fractions import Fraction as F

def hit(outs, unseen, k):  # P(at least one out in k cards)
    return 1 - F(comb(unseen - outs, k), comb(unseen, k))
pc = lambda x: float(x) * 100
print("flush draw 9 outs flop->river", pc(hit(9, 47, 2)), "turn->river", pc(F(9, 46)))
print("OESD 8 outs flop->river", pc(hit(8, 47, 2)))
print("gutshot 4 outs flop->river", pc(hit(4, 47, 2)))
print("15 outs turn->river", pc(F(15, 46)))
print("rule of 4, 9 outs:", 36, "exact", pc(hit(9, 47, 2)), "error pp", 36 - pc(hit(9, 47, 2)))
print("rule of 2, 9 outs:", 18, "exact", pc(F(9, 46)), "error pp", 18 - pc(F(9, 46)))
def pot(pot_, bet):
    return {"ratio": (pot_ + bet) / bet, "req_equity": bet / (pot_ + 2 * bet), "mdf": pot_ / (pot_ + bet)}
print("pot100 bet50", pot(100, 50)); print("half pot", pot(1, 0.5)); print("pot-size bet", pot(1, 1))
print("pot80 bet40", pot(80, 40))
# BB defends min-raise: pot before hero call = 2 (raise) + 1 (BB) + 0.5 (SB) = 3.5 ; hero calls 1 more
print("BB vs 2bb: call 1 into 3.5 -> req equity", 1 / (3.5 + 1), "ratio", 3.5 / 1)
print("AA combos", 6, "prob %", 100 * 6 / 1326, "1 in", 1326 / 6)
print("AK total", 16, "AK with one ace blocked", 3 * 4, "suited", 3, "offsuit", 9)
print("5-card flush excl SF", 5108, 100 * 5108 / comb(52, 5), "incl SF", 5148, 100 * 5148 / comb(52, 5))
print("set on flop from pair", pc(hit(2, 50, 3)))
print("C(52,5)", comb(52, 5), "C(52,7)", comb(52, 7), "C(52,2)", comb(52, 2))
