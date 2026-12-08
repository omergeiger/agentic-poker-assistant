# Cycle 40 - developer - H6 web chat page

Delegation: build hosted H6 (minimal web chat page behind IAP) plus H5/H3 follow-ups, mocked tests only.

Report:
- New src/poker_assistant/web.py (inline HTML/CSS/JS, per-response CSP nonce, stdlib only); hosted-only GET / in api.py (IAP identity checked first; local mode 404).
- Notice in sticky bar, refreshed from the `notice` field; Retry-After honored on 429/503; 404 resets session; textContent only; no browser storage.
- H5 follow-ups done in scripts/container_check.py (user check, ANTHROPIC prefix check, exit 3 on leftover container, static Dockerfile test). H3 follow-ups already covered by existing tests.
- Tests: tests/test_hosted_h6.py (9 new), tests/test_hosted_h5.py (7 new). Full suite 1401 passed, 1 skipped.
- No leftover servers or containers. JS only statically checked (no browser).
