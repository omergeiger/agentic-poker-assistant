# Cycle 19 - qa-engineer - integration tests and D12 guard tests

Delegation: add tests/integration/, verify D12 (a)-(c), run full mocked suites (O1, no live calls).

Report:
- Unit 936 pass + 5 strict xfail; integration 17/17 (new, tests/integration/test_pipeline.py, includes real Node Memory server); e2e 17/17; smoke PASS; stub grep clean; `git grep sk-ant-` 0 hits.
- D12 (b), (c) and auth hard stop: PASS. D12 (a): per-ask worst-case check PASS, but guard did not re-read the spend file per call (defect 2). D12 second layer: billing/spend-limit errors were retried (42-126 calls in a fake-client run) (defect 1, high).
- Key: ANTHROPIC_API_KEY unset in shell; secrets file exists (content not read).
- TEST_PLAN.md section 16 added.

Verdict: BLOCK live eval until the two defects are fixed (D12). Routed to developer.
