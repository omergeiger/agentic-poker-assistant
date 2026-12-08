## Last Updated
2026-12-08T08:17:50Z

## Current Phase
Cloud-Plan

## What We Did This Cycle
- Per A19 the architect wrote docs/DESIGN_HOSTED.md (status PROPOSED): hosted design with its own sign-off gate (H-D7). PRD.md and DESIGN.md untouched. DEPLOY_CLOUD_PLAN.md got a pointer and a price-status note. Docs only: no code, no live eval, no cloud resources, no server started.
- Design covers: app-level allowlist of per-user bearer tokens (ADR-24), allowlist in a Secret Manager secret with no-redeploy user changes (ADR-25), server-issued session ids bound to the user with identical 404 for foreign ids (ADR-26), per-user and global rate and cost limits (ADR-27), 30-day trace retention with a one-line notice, `PSA_LIVE_PLAY_POLICY` switch to refuse, increments H0-H5 (about 450 lines, no new dependency), test plan, rollout, cost estimate, risks, sign-off checklist.
- Found two existing issues, handled in the doc: A18 proposal's AC-37/AC-38 collide with PRD's AC-37 (renumbered AC-38/39, new FR-40, NFR-14, AC-40); Tracer.records grows without bound (bounded in H0).
- Prices: Cloud Run page fetches were truncated, so only some figures come from search summaries with URL and retrieval date 2026-12-08; the rest are marked "unverified - not retrieved" (D2).
- Acknowledged directives: A19, A18, A17, D1, D2, D3, D4, D5, D6, D7, D9, D10, D12

## Key Decisions
- Auth: app-level per-user token allowlist, not Cloud Run IAM invoker (IAM hides the caller identity from the app, so per-user limits and session ownership would be impossible, and each user would need a Google account).
- User changes without redeploy via a mounted Secret Manager secret (30 s poll in the app).
- Daily budgets in RAM are soft (reset on restart); the Anthropic workspace spend limit is the hard cap.
- Trace deletion is retention-based only (30 days); per-entry deletion is not promised.
- Implementation is blocked until human sign-off (H-D7); PRD and DESIGN remain approved and are not reopened.

## Next Action
Human reviews docs/DESIGN_HOSTED.md and answers Q-Hosted. On approval: apply the amendments as the doc specifies, then implement increments H0-H5 one at a time with mocked tests, then update DEPLOY_CLOUD_PLAN.md.

## Team State
Phase gates:
- PRD sign-off: approved (A1)
- Design sign-off: approved after changes (A7)
- Hosted design sign-off (H-D7): pending

Doc maturity (none / draft / reviewed / final):
- PRD.md: final
- DESIGN.md: final
- DESIGN_HOSTED.md: draft (architect, cycle 31)
- TEST_PLAN.md: reviewed
- EVAL_REPORT.md: reviewed (runs 1-7 plus A16 re-score)
- DEPLOY_LOCAL.md: final
- DEPLOY_CLOUD_PLAN.md: reviewed (pointer and price-status note added)
- PROPOSAL_MEMORY_AND_CLOUD.md: reviewed (superseded in part by DESIGN_HOSTED.md)
- golden_set.yaml: reviewed (50 items, locked by A13)

Build increments (todo / in-progress / reviewed / done):
1-8: done
Hosted H0-H5: todo (blocked on H-D7)

Tests (mocked): unit+integration+e2e 1237/1237; smoke PASS (rerun cycle 28). Docker build and mock-run check PASS (cycle 29). Not rerun this cycle (docs only).
Last eval (live run 7, re-scored under A16): overall 100, all categories 100; delivered untraceable 0, draft untraceable 1 (tracked); cost $0.5389; cumulative live spend $3.5941 of $5.00 (remaining $1.4059).
ANTHROPIC_API_KEY available: yes via the secrets file (loader check only; value never read)
Blockers: awaiting human approval of DESIGN_HOSTED.md (H-D7). Changes uncommitted; the loop owns git sync.

## Open Questions
Q-Hosted: docs/DESIGN_HOSTED.md is ready for sign-off. Approve, or list changes. Decisions D-1 to D-10 are in its section 16; the ones that matter most:
1. (Recommended) Approve as written: per-user token allowlist (D-1), Secret Manager mounted list (D-2), limits 10 req/min, 0.25 USD/day per user, 2.00 USD/day global (D-4), soft RAM counters (D-5), notice in the JSON field of POST /session and the first chat reply (D-6), env-var switch to refuse (D-7).
2. Approve with changes: name the decision IDs and the new values (for example different limits, or notice also inside the reply text).
3. Prefer Cloud Run IAM invoker list instead of app tokens: simpler, but no per-user limits or session ownership, and every user needs a Google account.
Also answer: (a) D-3: does your Google organisation allow unauthenticated Cloud Run invocation (needed for the app-level auth)? (b) D-9: what monthly limit will you set on the Anthropic workspace? (c) D-8: confirm question text is kept 30 days with retention-based deletion only.

## Loop Signal: block - awaiting hosted design sign-off (H-D7)
