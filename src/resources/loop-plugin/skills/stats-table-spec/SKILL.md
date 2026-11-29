---
name: stats-table-spec
description: Statistics-table specification - required tables, schemas, reproducible generation, validation checks and reference spot-checks. Apply when the poker-domain-expert defines table content, the architect designs schemas, the developer writes scripts/generate_tables.py, and the qa-engineer verifies the tables.
---

# stats-table-spec - Statistics Tables Specification

Every number the agent quotes comes from these tables or a deterministic tool (D2). This spec keeps the tables complete, reproducible and checked.

## Specification

### Location and generation

- Generator: `projects/<active_project>/scripts/generate_tables.py`, one command, no network, no randomness without a fixed seed.
- Output: `projects/<active_project>/data/tables/<name>.csv` (UTF-8, header row, `,` delimiter, `.` decimal). If the design also uses SQLite, `data/tables/poker_stats.sqlite` is built from the CSVs by the same script.
- `data/tables/MANIFEST.json`: for each table - row count, sha256 of the CSV, method (`exact` or `monte_carlo`), seed, samples, max standard error, generator version, generated_at.
- Reproducibility: running the generator twice produces byte-identical CSVs (excluding `generated_at` in the manifest).
- Probabilities are stored as fractions in [0, 1] with 6 decimals; display rounding happens in the agent.

### Required tables (minimum)

| Table | Key columns | Value columns | Method |
|---|---|---|---|
| `preflop_vs_random` | hand (169 canonical: `AA`, `AKs`, `AKo`, ...) | equity, win, tie, combos, rank | Monte Carlo with fixed seed (>= 200k trials per hand, std error <= 0.002) or exact |
| `headsup_matchups` | hand_a, hand_b (specific combos or canonical with suit pattern) | equity_a, win_a, tie, equity_b | exact enumeration over 5-card boards (1,712,304) for the chosen common matchups (at least: pair vs overcards, pair vs pair, dominated hands, suited connectors vs pair; >= 20 matchups) |
| `hand_category_probs` | category (high card ... straight flush/royal), context (`5card`, `7card`) | combos, probability | exact enumeration or combinatorial formula |
| `draw_probs` | draw (flush draw, OESD, gutshot, combo draw, set from pair, ...), street (flop->turn, turn->river, flop->river) | outs, probability | exact: 1 - C(unseen-outs, k)/C(unseen, k) |
| `outs_to_equity` | outs (1-20), street (flop->river, turn->river) | exact_probability, rule_of_2_4, error | exact formula |
| `pot_odds` | bet_fraction_of_pot (0.25, 0.33, 0.5, 0.66, 0.75, 1, 1.5, 2) | pot_odds_ratio, required_equity, mdf | exact formula: required_equity = bet / (pot + 2*bet) |
| `opening_ranges` | position (UTG, HJ, CO, BTN, SB), hand (169) | action (open/fold; SB may be open/limp/fold), source, assumptions | sourced: documented public baseline for 6-max 100bb cash |
| `combos` | hand class (pair, suited, offsuit) and blocker cases | combos | exact |

Deterministic calculation tools cover what tables do not (e.g. pot odds for arbitrary sizes, combos with given dead cards, equity of a specific hand vs a specific hand on a given board via enumeration). Each tool returns its inputs and outputs so the trace and output gate can match numbers.

### Validation checks (generator fails non-zero if any fails)

1. Row counts: `preflop_vs_random` = 169; `opening_ranges` = 169 x positions; combos total 1326 across the 169 hands.
2. Sums: hand-category probabilities sum to 1 (within 1e-9) for each context; combos sum to C(52,5) = 2,598,960 for 5-card and C(52,7) = 133,784,560 for 7-card.
3. Symmetry: for every matchup, equity_a + equity_b = 1 (within 1e-6).
4. Monotonicity: outs-to-equity is strictly increasing in outs; required equity increases with bet fraction.
5. Bounds: all probabilities in [0, 1].
6. Ranges: each position's open range is a superset of the earlier position's (UTG subset of HJ subset of CO subset of BTN), unless the source documents an exception.

### Reference spot-checks

Script `scripts/check_references.py` (or a test) compares at least 8 values to an independent known reference and fails if outside tolerance. Record the reference (book, published table or site) and the expected value in `data/tables/REFERENCES.md`. Examples: AA vs random about 85.2%; 72o vs random about 34.6%; 5-card flush probability 0.1965%; flush draw flop->river 9 outs about 35.0%; OESD flop->river about 31.5%; AKo vs QQ about 43%/57%. Tolerance: 0.5 percentage points for Monte Carlo values, exact match (to 4 decimals) for exact values.

## When to Apply

- Poker-domain-expert: chooses table content, the ranges source, and the references.
- Architect: writes schemas in DESIGN.md section 5 from this spec (may add columns, not remove).
- Developer: implements the generator, validations and spot-checks (Build increment 1).
- QA: runs the generator twice and compares hashes, runs validations and spot-checks; any failure blocks Build increment 2.
