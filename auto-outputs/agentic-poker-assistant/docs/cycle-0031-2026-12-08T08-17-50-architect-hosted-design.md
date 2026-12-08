# Cycle 31 - architect - hosted deployment design (A19)

## Delegation
Architect asked to write docs/DESIGN_HOSTED.md as a new document with its own sign-off gate (H-D7). PRD and DESIGN untouched. Paper only (D5), no code, no live eval, no servers.

## Report summary
- Files: docs/DESIGN_HOSTED.md (new, PROPOSED); docs/DEPLOY_CLOUD_PLAN.md (pointer plus price-status note: sections 3, 9, 10 prices "unverified - not retrieved").
- Auth (ADR-24): app-level allowlist of per-user bearer tokens (SHA-256 hashes). Cloud Run IAM invoker rejected as primary: the app never learns the caller, so per-user limits and session ownership are impossible, and every user would need a Google account. Identical 401 for rejects; /health is the only open route.
- User management (ADR-25): allowlist in one Secret Manager secret mounted as a volume; admin script plus `gcloud secrets versions add`, no redeploy; app re-reads at most every 30 s; fails closed at startup, keeps last good list on later reload failure. Platform refresh delay to be measured at rollout.
- Sessions (ADR-26): server-issued 128-bit ids bound to the user; foreign, missing or expired id gives the same 404; max 3 sessions per user.
- Limits (ADR-27): per user 10 req/min, 1 in flight, 0.25 USD/day; global 30 req/min, 2.00 USD/day; auth-failure throttle 20/min. RAM counters reset on restart, so daily budgets are soft; the Anthropic workspace limit is the hard cap.
- Traces: question text kept, 30-day Cloud Logging bucket; one-line notice in POST /session response, first chat reply field and README; retention-based deletion only.
- Live play: PSA_LIVE_PLAY_POLICY env var, new revision, no rebuild; ends in-RAM sessions.
- Increments H0-H5, about 450 lines, no new dependency. Found existing defects: AC-37/38 number collision (renumbered AC-38/39, new FR-40, NFR-14, AC-40, ADR-24+) and unbounded Tracer.records (fixed in H0).
- Prices: fetched pages truncated; figures in section 10 come from search summaries with URL and 2026-12-08; the rest marked unverified.
- Open decisions D-1..D-10 in section 16.
- No processes started or left running; key not read.

## Verdict
Design doc produced (draft). Needs human sign-off (H-D7) before any implementation.
