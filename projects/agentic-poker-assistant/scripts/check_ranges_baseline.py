"""Expands data/source/opening_ranges_baseline.txt, checks nesting and prints combos and percent. Run: python3 -I check_ranges_baseline.py"""
import pathlib, sys
R = "AKQJT98765432"
def exp(tok):
    if "-" in tok:
        lo, hi = tok.split("-")
        if lo[0] == lo[1]:
            i, j = sorted((R.index(lo[0]), R.index(hi[0]))); return [R[k] * 2 for k in range(i, j + 1)]
        i, j = sorted((R.index(lo[1]), R.index(hi[1]))); return [lo[0] + R[k] + lo[2] for k in range(i, j + 1)]
    if tok.endswith("+"):
        t = tok[:-1]
        if t[0] == t[1]: return [R[k] * 2 for k in range(R.index(t[0]) + 1)]
        return [t[0] + R[k] + t[2] for k in range(R.index(t[0]) + 1, R.index(t[1]) + 1)]
    return [tok]
def combos(h): return 6 if h[0] == h[1] else (4 if h[2] == "s" else 12)
path = pathlib.Path(__file__).resolve().parent.parent / "data/source/opening_ranges_baseline.txt"
rng = {}
for line in path.read_text().splitlines():
    if line.startswith("#") or ":" not in line: continue
    pos, toks = line.split(":", 1)
    rng[pos] = {h for t in toks.split() for h in exp(t)}
prev = set(); ok = True
for pos in ["UTG", "HJ", "CO", "BTN", "SB"]:
    c = sum(combos(h) for h in rng[pos])
    nested = prev <= rng[pos] if pos != "SB" else True
    ok &= nested
    print(f"{pos}: {len(rng[pos])} hands, {c} combos, {100 * c / 1326:.1f}%, nested={nested}")
    if pos != "SB": prev = rng[pos]
sys.exit(0 if ok else 1)
