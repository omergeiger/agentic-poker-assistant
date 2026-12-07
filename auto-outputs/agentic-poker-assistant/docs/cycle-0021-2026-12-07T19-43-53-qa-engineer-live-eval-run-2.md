# Cycle 21 - qa-engineer - live eval run 2

Delegation: rerun mocked gates and D12 guards, then one live run under A9.

Evidence: 1085 mocked tests pass, smoke PASS, key available (value never read). Live run 2 (claude-sonnet-5-5, 54 asks): overall 90.0, situation 65.0 (FAIL, needs 75), statistics 86.4, ranges 100, concept 100, out-of-scope all 2, adversarial all 2, untraceable 0. Cost $0.4664, cumulative $1.0793 of $5.00. HTTP 400 did not recur.
Failures: SIT-002 wrong pot (hero call counted, 18.2% vs 22.2%); missing-wording partials SIT-003, SIT-004, SIT-006, SIT-008, SIT-010, STAT-001, STAT-002, STAT-011.
Defect: evalkit.harness has no __main__ guard (silent no-op); live run uses `python -m poker_assistant eval --mode live --approve-live`.
Verdict: eval gate BLOCKED on situation only. No third run.
