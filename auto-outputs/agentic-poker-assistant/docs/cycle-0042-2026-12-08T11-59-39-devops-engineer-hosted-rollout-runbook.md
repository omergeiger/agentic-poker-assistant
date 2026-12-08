# Cycle 42 - devops-engineer - hosted rollout runbook

Delegation: write a paper-only hosted rollout runbook into docs/DEPLOY_CLOUD_PLAN.md (D5, D6).

Report: appended section 14 (prerequisites, one-time IAP setup with no org, Secret Manager, deploy command with PSA_HOSTED=1, PSA_IAP_AUDIENCE, PSA_LLM=live, max instances 1, access list management, live_play_policy switch, spend limits, 30-day retention, rollback and teardown, zero-fixed-cost table with sourced prices, AT-1..AT-6 checklist with AT-4 go/no-go).

Gate evidence: no em dashes, no key-shaped strings; no cloud, Docker, server or network commands run; API key never read. Prices copied from DESIGN_HOSTED section 10 with URL and 2026-12-08 retrieval date. A few gcloud flags marked "verify with --help". Verdict: delivered.
