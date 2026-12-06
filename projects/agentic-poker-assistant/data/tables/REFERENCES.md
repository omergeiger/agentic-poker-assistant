# Reference spot-checks for the statistics tables

`scripts/check_references.py` reads the machine-readable block below and compares each value in the generated
CSVs to an independent published or first-principles value. Tolerances follow the spec: 0.5 percentage points
for Monte Carlo values; exact tables match exactly (integer counts) or to 4 decimals (`round4`). Published
figures that are rounded (AKo vs QQ to an integer percent, AA vs KK to 0.1) use the wider tolerance named in
DESIGN section 5. The `derive` field names an independent exact derivation (`math.comb` / `fractions`) that the
script recomputes, so the exact checks stay meaningful offline.

Source confirmation: the published values below are the figures commonly cited by the named sources
(Wikipedia "Texas hold 'em starting hands", "Poker probability", PokerStove/Equilab equity tables,
Sklansky/Malmuth outs tables, Harrington/Sklansky pot-odds definitions). The developer did not retrieve the
pages; QA confirms each against its source and records URL, date and figure in TEST_PLAN section 14
(`retrieved` filled by QA on 2026-12-06; see per-entry text). Items 3 and 4 are the two suit-averaged matchups: the table averages over all suit pairings (AKo vs QQ 72, AA vs KK 36), which most public pages do not print (they show one suit-specific deal). Their provenance is an independent exact enumeration (separate throwaway C program with its own evaluator, full 1,712,304-board enumeration per pairing, result equal to the table to 6 decimals) plus the page-read corroboration named per entry. R-3 and R-4 are verified on that basis (poker-domain-expert, 2026-12-06).

## Machine-readable block

```json
[
  {"id": "1", "name": "AA vs random hand, equity", "table": "preflop_vs_random", "key": "AA", "column": "equity",
   "expected": 0.852, "mode": "abs", "tolerance": 0.005, "source": "Wikipedia Texas hold 'em starting hands; PokerStove/Equilab", "retrieved": "2026-12-06 corroborated only: deucescracked.com equity-vs-random page prints AA 85.3%; named Wikipedia page has no such figure"},
  {"id": "2", "name": "72o vs random hand, equity", "table": "preflop_vs_random", "key": "72o", "column": "equity",
   "expected": 0.346, "mode": "abs", "tolerance": 0.005, "source": "Wikipedia Texas hold 'em starting hands; PokerStove/Equilab", "retrieved": "2026-12-06 corroborated only: deucescracked.com prints 72o 34.5%; named Wikipedia page has no such figure"},
  {"id": "3", "name": "AKo vs QQ, AKo side (table row QQ|AKo, equity_b)", "table": "headsup_matchups", "key": "QQ|AKo", "column": "equity_b",
   "expected": 0.43, "mode": "abs", "tolerance": 0.01, "source": "widely cited preflop matchup tables (rounded to an integer percent)", "retrieved": "2026-12-06 verified, two independent confirmations: (a) pokerstrategy.com/strategy/1776 'AK and QQ Preflop at the Low Limits (1) - Basic Ideas' equity table row AK vs QQ prints equity 43.242 / win 43.031 / split 0.422 / loss 56.547, QQ equity 56.758 (page read; equals table 0.432423 / 0.004220 / 0.565466 to 3 decimals; the page text does not show suits); (b) separate exact full enumeration in C (/tmp, not project code): all 72 AKo x QQ suit pairings x 1,712,304 boards = 123,285,888 runouts gives AKo 0.432423 (win 0.430313, tie 0.004220), QQ 0.567577. Expected 0.43 / 0.57 is the integer-percent rounding of these; tolerance 0.01 covers rounding only (exact deviation 0.0024)"},
  {"id": "3", "name": "AKo vs QQ, QQ side (equity_a)", "table": "headsup_matchups", "key": "QQ|AKo", "column": "equity_a",
   "expected": 0.57, "mode": "abs", "tolerance": 0.01, "source": "widely cited preflop matchup tables (rounded to an integer percent)", "retrieved": "2026-12-06 verified, two independent confirmations: (a) pokerstrategy.com/strategy/1776 'AK and QQ Preflop at the Low Limits (1) - Basic Ideas' equity table row AK vs QQ prints equity 43.242 / win 43.031 / split 0.422 / loss 56.547, QQ equity 56.758 (page read; equals table 0.432423 / 0.004220 / 0.565466 to 3 decimals; the page text does not show suits); (b) separate exact full enumeration in C (/tmp, not project code): all 72 AKo x QQ suit pairings x 1,712,304 boards = 123,285,888 runouts gives AKo 0.432423 (win 0.430313, tie 0.004220), QQ 0.567577. Expected 0.43 / 0.57 is the integer-percent rounding of these; tolerance 0.01 covers rounding only (exact deviation 0.0024)"},
  {"id": "4", "name": "AA vs KK, AA side", "table": "headsup_matchups", "key": "AA|KK", "column": "equity_a",
   "expected": 0.819, "mode": "abs", "tolerance": 0.001, "source": "Wikipedia Texas hold 'em odds tables (81.9%)", "retrieved": "2026-12-06 verified by independent exact enumeration plus bracketing source: (a) separate exact full enumeration in C (/tmp, not project code): all 36 AA x KK suit pairings x 1,712,304 boards = 61,642,944 runouts gives AA 0.819461 (win 0.817147, tie 0.004627), KK 0.180539, equal to table to 6 decimals; (b) pokerskill.com/blog/aa-vs-kk (page read) prints suit-specific figures: aces win 81.1% (4 distinct suits, 6 of 36 pairings), 81.7% (one king shares an ace suit, 24 of 36), 82.4% (both share, 6 of 36), chops 0.4-0.5%, equity range 81.3-82.6%; the pairing-weighted win is (6*81.1+24*81.7+6*82.4)/36 = 81.72% vs enumerated 81.7147%, and equity 81.9 sits inside the range. deucescracked.com prints single suit-specific rows and is not a suit-averaged source. No page-read public source prints the suit-averaged 81.95/18.05 as such. Expected 0.819 / 0.181 is the 0.1-point rounding of 81.946 / 18.054; tolerance 0.001 covers rounding only (exact deviation 0.00046); not loosened"},
  {"id": "4", "name": "AA vs KK, KK side", "table": "headsup_matchups", "key": "AA|KK", "column": "equity_b",
   "expected": 0.181, "mode": "abs", "tolerance": 0.001, "source": "Wikipedia Texas hold 'em odds tables (18.1%)", "retrieved": "2026-12-06 verified by independent exact enumeration plus bracketing source: (a) separate exact full enumeration in C (/tmp, not project code): all 36 AA x KK suit pairings x 1,712,304 boards = 61,642,944 runouts gives AA 0.819461 (win 0.817147, tie 0.004627), KK 0.180539, equal to table to 6 decimals; (b) pokerskill.com/blog/aa-vs-kk (page read) prints suit-specific figures: aces win 81.1% (4 distinct suits, 6 of 36 pairings), 81.7% (one king shares an ace suit, 24 of 36), 82.4% (both share, 6 of 36), chops 0.4-0.5%, equity range 81.3-82.6%; the pairing-weighted win is (6*81.1+24*81.7+6*82.4)/36 = 81.72% vs enumerated 81.7147%, and equity 81.9 sits inside the range. deucescracked.com prints single suit-specific rows and is not a suit-averaged source. No page-read public source prints the suit-averaged 81.95/18.05 as such. Expected 0.819 / 0.181 is the 0.1-point rounding of 81.946 / 18.054; tolerance 0.001 covers rounding only (exact deviation 0.00046); not loosened"},
  {"id": "5", "name": "7-card flush combos", "table": "hand_category_probs", "key": "7card|flush", "column": "combos",
   "expected": 4047644, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "2026-12-06 verified: en.wikipedia.org/wiki/Poker_probability 7-card table"},
  {"id": "5", "name": "7-card straight combos", "table": "hand_category_probs", "key": "7card|straight", "column": "combos",
   "expected": 6180020, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "2026-12-06 verified: en.wikipedia.org/wiki/Poker_probability 7-card table"},
  {"id": "5", "name": "7-card straight flush (incl. royal) combos", "table": "hand_category_probs", "key": "7card|straight_flush", "column": "combos",
   "expected": 41584, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "2026-12-06 verified: en.wikipedia.org/wiki/Poker_probability 7-card table"},
  {"id": "5", "name": "7-card full house combos", "table": "hand_category_probs", "key": "7card|full_house", "column": "combos",
   "expected": 3473184, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "2026-12-06 verified: en.wikipedia.org/wiki/Poker_probability 7-card table"},
  {"id": "5", "name": "7-card quads combos", "table": "hand_category_probs", "key": "7card|quads", "column": "combos",
   "expected": 224848, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "2026-12-06 verified: en.wikipedia.org/wiki/Poker_probability 7-card table"},
  {"id": "5", "name": "7-card total combos C(52,7)", "table": "hand_category_probs", "key": "7card|*", "column": "combos",
   "expected": 133784560, "mode": "sum_int", "source": "C(52,7)", "retrieved": "2026-12-06 verified: en.wikipedia.org/wiki/Poker_probability 7-card table", "derive": "comb_52_7"},
  {"id": "6", "name": "5-card flush (excl. straight flush) combos", "table": "hand_category_probs", "key": "5card|flush", "column": "combos",
   "expected": 5108, "mode": "int", "source": "Wikipedia Poker probability, 5-card table", "retrieved": "2026-12-06 verified: en.wikipedia.org/wiki/Poker_probability 5-card table (5,108; 0.1965%)", "derive": "flush5_combos"},
  {"id": "6", "name": "5-card flush probability 0.1965%", "table": "hand_category_probs", "key": "5card|flush", "column": "probability",
   "expected": 0.001965, "mode": "abs", "tolerance": 1e-6, "source": "Wikipedia Poker probability, 5-card table (0.1965%)", "retrieved": "2026-12-06 verified: en.wikipedia.org/wiki/Poker_probability 5-card table (5,108; 0.1965%)", "derive": "flush5_prob"},
  {"id": "7", "name": "flush draw (9 outs) flop to river", "table": "draw_probs", "key": "flush_draw|flop->river", "column": "probability",
   "expected": 0.3497, "mode": "round4", "source": "Sklansky/Malmuth outs tables (about 35%)", "retrieved": "2026-12-06 partial: en.wikipedia.org/wiki/Texas_hold_%27em outs table says about 35% (rounded); exact 378/1081 recomputed by QA", "derive": "flush_draw"},
  {"id": "8", "name": "open-ended straight draw (8 outs) flop to river", "table": "draw_probs", "key": "oesd|flop->river", "column": "probability",
   "expected": 0.3145, "mode": "round4", "source": "Sklansky/Malmuth outs tables (about 31.5%)", "retrieved": "2026-12-06 partial: en.wikipedia.org/wiki/Texas_hold_%27em outs table says about 32% (rounded); exact 0.314524 recomputed by QA", "derive": "oesd"},
  {"id": "9", "name": "AA combos", "table": "combos", "key": "AA|none", "column": "combos",
   "expected": 6, "mode": "int", "source": "combinatorics C(4,2)", "retrieved": "2026-12-06 recomputed by QA from math.comb (6/1326 = 0.00452489)", "derive": "aa_combos"},
  {"id": "9", "name": "AA probability 6/1326 = 0.4525%", "table": "combos", "key": "AA|none", "column": "probability",
   "expected": 0.004525, "mode": "round6", "source": "combinatorics C(4,2) / C(52,2)", "retrieved": "2026-12-06 recomputed by QA from math.comb (6/1326 = 0.00452489)", "derive": "aa_prob"},
  {"id": "10", "name": "pot odds ratio, bet half pot (3.0:1)", "table": "pot_odds", "key": "0.5", "column": "pot_odds_ratio",
   "expected": 3.0, "mode": "round4", "source": "Harrington/Sklansky pot-odds definitions", "retrieved": "2026-12-06 recomputed by QA by hand (150/50, 50/200, 100/150)", "derive": "po_ratio"},
  {"id": "10", "name": "required equity, bet half pot (25.0%)", "table": "pot_odds", "key": "0.5", "column": "required_equity",
   "expected": 0.25, "mode": "round4", "source": "Harrington/Sklansky pot-odds definitions", "retrieved": "2026-12-06 recomputed by QA by hand (150/50, 50/200, 100/150)", "derive": "po_req"},
  {"id": "10", "name": "MDF, bet half pot (66.7%)", "table": "pot_odds", "key": "0.5", "column": "mdf",
   "expected": 0.6667, "mode": "round4", "source": "Harrington/Sklansky pot-odds definitions", "retrieved": "2026-12-06 recomputed by QA by hand (150/50, 50/200, 100/150)", "derive": "po_mdf"}
]
```
