# Cycle 21 - architect - A10/A11/A12 doc amendments

Delegation: apply A10 (actual-cost preflight), A11 (pp precision), A12 (gate exemption tightening) to DESIGN, PRD 4.1.1, TEST_PLAN.

Report: DESIGN 4.2, 4.8, ADR-8 (A10 amendment), new ADR-20 (A12, A11); PRD 4.1.1 pp rule; TEST_PLAN section 6 A10 paragraph and section 7 rows 29-36.
Rules fixed: remaining >= 3 x last ledger cost (first run keeps worst-case rule, corrupt ledger refuses); fmt_pp 1 decimal, 2 below 1 pp; rank look-ahead within 2 words; tool-side deck_size and blinds, exemptions removed with tool values.
Conflicts: code showed error_pp with 1 decimal always (incomplete under A11); blinds had no tool-side value yet.
Verdict: docs done. Q-Decimals resolved by A11.
