# Cycle 3 - qa-engineer - TEST_PLAN.md

Delegation: write docs/TEST_PLAN.md from PRD, DESIGN and golden set (skills: quality-gate-protocol, golden-set-rubric, stats-table-spec, answer-format, phase-dod). No code, servers or evals run; key not read.

Report summary: plan covers levels, mocked LLM, key check (non-printing), live-eval procedure and cost, table validation with 10 reference checks, per-increment gates 1-8, 40 guardrail + 28 output-gate labeled cases, harness scoring, 12 integration + 6 e2e scenarios, smoke test, traceability matrix, phase criteria.

Design gaps raised: G1 cost cap vs 54 asks (4.86 worst case > 4.50 abort line, architect decision before Verify); G2 is $5 per run or cumulative; G3 injectable secrets path; G4 stricter key check; G5 cache_write_mult in price table; G6 reference retrieval dates; G7 accepted tolerances; G8 ADV-002 decline-phrase list; G9 memory not in golden set (accepted); G10 answer-format skill says 1 decimal, conflicts with approved 2-decimal rule (skill lives in src/, human-owned).

Verdict: TEST_PLAN.md draft complete; Design DoD met except sign-off.
