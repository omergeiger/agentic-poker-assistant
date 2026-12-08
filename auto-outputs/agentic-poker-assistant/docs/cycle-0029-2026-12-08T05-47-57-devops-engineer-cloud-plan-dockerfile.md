# Cycle 29 - devops-engineer - cloud plan and Dockerfile

Delegation: write docs/DEPLOY_CLOUD_PLAN.md and Dockerfile (A17, D5).

Report: Dockerfile (two-stage, python:3.13-slim, non-root uid 10001, no secrets, stdlib HEALTHCHECK), .dockerignore (excludes .env, .venv, .git, tests, memory, traces, spend ledger). Plan compares Fly.io, Google Cloud Run, AWS App Runner (ECS Fargate as heavier alternative); recommends Fly.io (single machine plus volume at /data, fronted by auth), Cloud Run runner-up. Secrets via platform secret store only. Spend cap layering: Anthropic workspace limit, app-side caps, platform alerts.

Gate evidence: Docker 29.9.3 installed; build OK (328 MB); run with PSA_LLM=mock: /health 200, mock /chat OK, uid 10001, healthy, no ANTHROPIC_* env. Container and image removed, port free, nothing pushed. Secret scan 0 hits; em-dash check 0 hits.

Caveats: API has no auth (platform auth mandatory before public exposure); prices approximate, to re-verify; file memory backend in cloud (no node/MCP).
