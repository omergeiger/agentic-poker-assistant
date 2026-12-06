# Cycle 4 - architect - apply G1 and G8 (A7)

Delegation: apply human changes G1 and G8 (plus A5 cumulative cap, A6 skill rule) to DESIGN.md and TEST_PLAN.md.

Report: per-ask cap lowered to $0.08; preflight counts asks (54 x 0.08 = $4.32); $4.50 abort line kept; $5 cap cumulative via data/eval_spend.jsonl ledger (abort line min(4.50, 5.00 - spent)); ADR-8 updated; ADR-10 added (verbatim decline phrase); new section 4.9a with the phrase list; ADR-7 resolved by A6; TEST_PLAN lines 55, 60, 63, 103, 104, 203 and gaps G1, G2, G8, G10 updated.

Verdict: applied. Architect's rerun rule: refuse only if remaining <= 0, else cap the abort line at what is left. Stale-figure grep clean, no em dashes. D11 human approval still applies per run.
