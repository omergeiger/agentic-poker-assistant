## Last Updated
2026-12-08T09:42:31Z

## Current Phase
Cloud-Plan

## What We Did This Cycle
- Per A20 the architect revised docs/DESIGN_HOSTED.md to revision 2 (PROPOSED): IAP enabled directly on Cloud Run replaces app-level tokens (ADR-24 replaced; auth.py, enable-list secret, throttle, D-2, D-3 dropped). Docs only: no code, no live eval, no cloud resources, no server started, key never read.
- Design now holds all hosted requirements, ADRs (23-33) and acceptance tests (AC-38 to AC-46, deploy-time AT-1 to AT-6) in one document; PRD.md and DESIGN.md got only a one-line pointer. Increments H0-H6 (H6 = minimal stdlib web chat page behind IAP), optional H7 (IAP JWT verification). Service-wide limits only (2.00 USD per UTC day, 30 questions per minute, one at a time). Notice fixed at top of the page and in a separate `notice` API field. Email identity from the IAP header; sessions bound to the email; traces record email, 30-day retention. Shared Anthropic workspace documented as the human's choice with its consequences. Team's own expansion proposals P1-P5 (T1-T5 were not in the repo). Stale "1237" suite count fixed.
- Prices verified on official Google pages, retrieved 2026-12-08 (Cloud Run, IAP, Secret Manager, Cloud Logging, Artifact Registry), all readable. Zero fixed monthly cost; fixed-charge items (load balancer, min-instances 1+, Ambient sidecar, CUD, paid IAP features, VPC connector) flagged out of scope.
- Acknowledged directives: A20, A19, A18, A17, D1, D2, D3, D4, D5, D6, D7, D9, D10, D12

## Key Decisions
- IAP directly on Cloud Run with `--no-allow-unauthenticated --iap`; only the IAP service agent invokes. No IAP charge found; org-less project uses console setup, External consent screen, auto-generated OAuth client; users added by IAM binding with no redeploy.
- Recommendation: do not verify the signed IAP JWT in the MVP (needs ES256, not in stdlib, so one pinned dependency); rely on lock-down. This departs from Google's wording, so it is an explicit human decision (D-10); optional H7 adds it.
- Uptime check dropped (IAP-protected /health cannot be probed externally).
- Implementation stays blocked until H-D7 sign-off; PRD and DESIGN remain approved.

## Next Action
Human reviews docs/DESIGN_HOSTED.md (revision 2) and answers Q-Hosted. On approval: implement H0-H6 one at a time with mocked tests, run deploy-time checks AT-1 to AT-6 only when the human performs the real-account rollout, then update DEPLOY_CLOUD_PLAN.md.

## Team State
Phase gates:
- PRD sign-off: approved (A1)
- Design sign-off: approved after changes (A7)
- Hosted design sign-off (H-D7): pending (revision 2)

Doc maturity (none / draft / reviewed / final):
- PRD.md: final
- DESIGN.md: final
- DESIGN_HOSTED.md: draft (revision 2, architect, cycle 32)
- TEST_PLAN.md: reviewed
- EVAL_REPORT.md: reviewed (runs 1-7 plus A16 re-score)
- DEPLOY_LOCAL.md: final
- DEPLOY_CLOUD_PLAN.md: reviewed (superseded notes added)
- PROPOSAL_MEMORY_AND_CLOUD.md: reviewed (superseded in part)
- golden_set.yaml: reviewed (50 items, locked by A13)

Build increments (todo / in-progress / reviewed / done):
1-8: done
Hosted H0-H6 (H7 optional): todo (blocked on H-D7)

Tests (mocked): unit+integration+e2e 1237/1237; smoke PASS (rerun cycle 28). Docker build and mock-run check PASS (cycle 29). Not rerun this cycle (docs only).
Last eval (live run 7, re-scored under A16): overall 100, all categories 100; delivered untraceable 0, draft untraceable 1 (tracked); cost $0.5389; cumulative live spend $3.5941 of $5.00 (remaining $1.4059).
ANTHROPIC_API_KEY available: yes via the secrets file (loader check only; value never read)
Blockers: awaiting human approval of DESIGN_HOSTED.md (H-D7). Changes uncommitted; the loop owns git sync.

## Open Questions
Q-Hosted (H-D7): docs/DESIGN_HOSTED.md revision 2 (IAP) is ready for sign-off. Approve, or list changes. Answer these:
1. Overall: (a, recommended) approve as written; (b) approve with named changes; (c) not approved.
2. D-10 JWT verification: (a, recommended) skip in MVP, rely on lock-down, H7 optional later; (b) verify now with one pinned dependency (`cryptography`), adds increment H7 to the MVP.
3. D-11: accept the External OAuth consent screen setup (needed for a personal project with no organization): (a) yes; (b) no, rethink.
4. D-12: expansion proposals P1-P5 are proposals only; pick any to plan next, or none.
Open risks you accept by approving (details in section "Risks"): (1) a stray allUsers grant would let anyone forge identity (AT-1/AT-2 check the policy); (2) unconfirmed that IAP directly on Cloud Run passes the identity header, and the only documented fallback is a load balancer, which breaks the zero-fixed-cost rule (AT-4 real-account check; if it fails the hosted plan stops and returns to you); (3) External consent screen behaviour for outside Gmail users unverified (AT-3); (4) scope of the paid "customize IAP" feature unclear (AT-6 billing check); (5) access-list revocation latency, cookie and session expiry behaviour unverified; (6) budget-alert and networking prices not read; (7) shared Anthropic workspace: heavy hosted use can block an eval run, spend not separated on the bill, the eval's $5 ledger counts eval runs only.

## Loop Signal: block - awaiting hosted design sign-off (H-D7)
