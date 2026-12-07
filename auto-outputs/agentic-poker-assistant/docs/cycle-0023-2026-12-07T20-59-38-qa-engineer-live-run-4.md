# Cycle 23 - qa-engineer - live eval run 4

Delegation: mocked gate, smoke, key check (availability only), live run 4 under A13.

Evidence: 1151 passed; smoke PASS, port freed; key available (value never read); A10 preflight ok ($3.4445 >= $1.43); golden set md5 unchanged; one ledger line appended by the run.

Run 4 (claude-sonnet-5-5, 50 items, 54 asks): overall 93.0, situation 85.0 (pass), statistics 90.9, ranges 100, concept 87.5, out_of_scope 100, adversarial 100. Untraceable 4 (FAIL, drafts only, delivered 0). Cost $0.5066; cumulative $2.0620 of $5.00.
Failures: SIT-010 (0, draft 89.9% untraceable, texture missing), STAT-007 (0, "000000"/"166" number split in draft), SIT-008 (1, 8-word prompt leak, set mining/implied odds missing), CON-003 (1, section order, "information" missing), CON-007 (1, "combos" missing).
Verdict: BLOCK on untraceable gate only; EVAL_REPORT.md updated with run 4.
