# Cycle 19 - developer - D12 guard fixes

Delegation: fix the two QA defects (no live calls).

Report:
- llm.py `_convert_error`: new non-retryable `billing` kind (402; 400/403/429 mentioning credit, billing, spend/usage limit, payment). Ordinary 429 stays retryable.
- evalkit/harness.py `_AuthWatch` is now the per-call guard: reads the spend file fresh before every live call, refuses if recorded + this run's calls + 0.08 worst case > 5.00; corrupt file = refuse. `run_eval` aborts at first billing error or refusal, keeps the ledger line.
- tests/test_d12_guard.py: xfail markers removed, 23 pass; two tests rewritten (behavioural guard test; non-billing 400 case).
- Full suite 975 pass, 0 fail (one test added after that run; not re-run in full by developer).

Verdict: fixed, pending independent QA re-run next cycle before any live call.
