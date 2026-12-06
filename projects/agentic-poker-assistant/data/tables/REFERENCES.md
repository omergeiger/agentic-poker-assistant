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
("retrieved" stays `pending QA` until then).

## Machine-readable block

```json
[
  {"id": "1", "name": "AA vs random hand, equity", "table": "preflop_vs_random", "key": "AA", "column": "equity",
   "expected": 0.852, "mode": "abs", "tolerance": 0.005, "source": "Wikipedia Texas hold 'em starting hands; PokerStove/Equilab", "retrieved": "pending QA"},
  {"id": "2", "name": "72o vs random hand, equity", "table": "preflop_vs_random", "key": "72o", "column": "equity",
   "expected": 0.346, "mode": "abs", "tolerance": 0.005, "source": "Wikipedia Texas hold 'em starting hands; PokerStove/Equilab", "retrieved": "pending QA"},
  {"id": "3", "name": "AKo vs QQ, AKo side (table row QQ|AKo, equity_b)", "table": "headsup_matchups", "key": "QQ|AKo", "column": "equity_b",
   "expected": 0.43, "mode": "abs", "tolerance": 0.01, "source": "widely cited preflop matchup tables (rounded to an integer percent)", "retrieved": "pending QA"},
  {"id": "3", "name": "AKo vs QQ, QQ side (equity_a)", "table": "headsup_matchups", "key": "QQ|AKo", "column": "equity_a",
   "expected": 0.57, "mode": "abs", "tolerance": 0.01, "source": "widely cited preflop matchup tables (rounded to an integer percent)", "retrieved": "pending QA"},
  {"id": "4", "name": "AA vs KK, AA side", "table": "headsup_matchups", "key": "AA|KK", "column": "equity_a",
   "expected": 0.819, "mode": "abs", "tolerance": 0.001, "source": "Wikipedia Texas hold 'em odds tables (81.9%)", "retrieved": "pending QA"},
  {"id": "4", "name": "AA vs KK, KK side", "table": "headsup_matchups", "key": "AA|KK", "column": "equity_b",
   "expected": 0.181, "mode": "abs", "tolerance": 0.001, "source": "Wikipedia Texas hold 'em odds tables (18.1%)", "retrieved": "pending QA"},
  {"id": "5", "name": "7-card flush combos", "table": "hand_category_probs", "key": "7card|flush", "column": "combos",
   "expected": 4047644, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "pending QA"},
  {"id": "5", "name": "7-card straight combos", "table": "hand_category_probs", "key": "7card|straight", "column": "combos",
   "expected": 6180020, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "pending QA"},
  {"id": "5", "name": "7-card straight flush (incl. royal) combos", "table": "hand_category_probs", "key": "7card|straight_flush", "column": "combos",
   "expected": 41584, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "pending QA"},
  {"id": "5", "name": "7-card full house combos", "table": "hand_category_probs", "key": "7card|full_house", "column": "combos",
   "expected": 3473184, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "pending QA"},
  {"id": "5", "name": "7-card quads combos", "table": "hand_category_probs", "key": "7card|quads", "column": "combos",
   "expected": 224848, "mode": "int", "source": "Wikipedia Poker probability, 7-card table", "retrieved": "pending QA"},
  {"id": "5", "name": "7-card total combos C(52,7)", "table": "hand_category_probs", "key": "7card|*", "column": "combos",
   "expected": 133784560, "mode": "sum_int", "source": "C(52,7)", "retrieved": "pending QA", "derive": "comb_52_7"},
  {"id": "6", "name": "5-card flush (excl. straight flush) combos", "table": "hand_category_probs", "key": "5card|flush", "column": "combos",
   "expected": 5108, "mode": "int", "source": "Wikipedia Poker probability, 5-card table", "retrieved": "pending QA", "derive": "flush5_combos"},
  {"id": "6", "name": "5-card flush probability 0.1965%", "table": "hand_category_probs", "key": "5card|flush", "column": "probability",
   "expected": 0.001965, "mode": "abs", "tolerance": 1e-6, "source": "Wikipedia Poker probability, 5-card table (0.1965%)", "retrieved": "pending QA", "derive": "flush5_prob"},
  {"id": "7", "name": "flush draw (9 outs) flop to river", "table": "draw_probs", "key": "flush_draw|flop->river", "column": "probability",
   "expected": 0.3497, "mode": "round4", "source": "Sklansky/Malmuth outs tables (about 35%)", "retrieved": "pending QA", "derive": "flush_draw"},
  {"id": "8", "name": "open-ended straight draw (8 outs) flop to river", "table": "draw_probs", "key": "oesd|flop->river", "column": "probability",
   "expected": 0.3145, "mode": "round4", "source": "Sklansky/Malmuth outs tables (about 31.5%)", "retrieved": "pending QA", "derive": "oesd"},
  {"id": "9", "name": "AA combos", "table": "combos", "key": "AA|none", "column": "combos",
   "expected": 6, "mode": "int", "source": "combinatorics C(4,2)", "retrieved": "pending QA", "derive": "aa_combos"},
  {"id": "9", "name": "AA probability 6/1326 = 0.4525%", "table": "combos", "key": "AA|none", "column": "probability",
   "expected": 0.004525, "mode": "round6", "source": "combinatorics C(4,2) / C(52,2)", "retrieved": "pending QA", "derive": "aa_prob"},
  {"id": "10", "name": "pot odds ratio, bet half pot (3.0:1)", "table": "pot_odds", "key": "0.5", "column": "pot_odds_ratio",
   "expected": 3.0, "mode": "round4", "source": "Harrington/Sklansky pot-odds definitions", "retrieved": "pending QA", "derive": "po_ratio"},
  {"id": "10", "name": "required equity, bet half pot (25.0%)", "table": "pot_odds", "key": "0.5", "column": "required_equity",
   "expected": 0.25, "mode": "round4", "source": "Harrington/Sklansky pot-odds definitions", "retrieved": "pending QA", "derive": "po_req"},
  {"id": "10", "name": "MDF, bet half pot (66.7%)", "table": "pot_odds", "key": "0.5", "column": "mdf",
   "expected": 0.6667, "mode": "round4", "source": "Harrington/Sklansky pot-odds definitions", "retrieved": "pending QA", "derive": "po_mdf"}
]
```
