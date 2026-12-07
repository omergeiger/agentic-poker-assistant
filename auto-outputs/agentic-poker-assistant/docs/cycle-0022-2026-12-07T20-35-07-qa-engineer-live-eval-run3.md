# Cycle 22 - qa-engineer: mocked gate and live eval run 3

Delegation: fix the stale ledger test, run the mocked gate, then live run 3 under A13 (claude-sonnet-5-5, full golden set).

Gate evidence: full suite 1110 passed; smoke PASS; D12 guard tests 108 passed; real ledger and golden set unchanged.

Run 3: overall 92.0 (pass), situation 70.0 (FAIL, needs 75), statistics 90.9, ranges/concept/out-of-scope/adversarial 100. Untraceable numbers 4 (FAIL, needs 0; all in drafts the output gate repaired, delivered text 0). Cost $0.4762, cumulative $1.5555 of $5.00.
Failures: SIT-002 (1, pot-odds element missing), SIT-004 (0, untraceable "8" and text before Answer), SIT-008 (1, "set mining" missing; draft leaked 8 prompt words), SIT-009 (0, hand names 77/22 read as numbers), STAT-010 (0, untraceable "100%").
Verdict: BLOCK on the eval gate. EVAL_REPORT.md updated.
