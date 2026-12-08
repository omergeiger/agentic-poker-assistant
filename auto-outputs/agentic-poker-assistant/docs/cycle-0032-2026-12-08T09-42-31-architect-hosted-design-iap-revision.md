# Cycle 32 - architect - hosted design revision 2 (IAP)

## Delegation
Architect revised docs/DESIGN_HOSTED.md per A20 (IAP on Cloud Run replaces app tokens). Docs only; D5 held (no cloud, spend, server, live eval; key never read).

## Report
- DESIGN_HOSTED.md rewritten as revision 2 (PROPOSED): FR-40 to FR-44, NFR-14/15, AC-18b, AC-38 to AC-46, deploy-time tests AT-1 to AT-6, ADR-23 to ADR-33. Increments H0-H6 (H6 = web chat page), optional H7 (IAP JWT verification). Token auth, allowlist secret, D-2, D-3 dropped. Stale suite count fixed (1237).
- PRD.md and DESIGN.md: one pointer line each. DEPLOY_CLOUD_PLAN.md and PROPOSAL_MEMORY_AND_CLOUD.md: superseded notes.
- Prices read 2026-12-08 from official Google pages (all five readable): Cloud Run (CPU 0.000024/vCPU-s, mem 0.0000025/GiB-s, 0.40/M requests, free tier), IAP no charge, Secret Manager, Cloud Logging (0.50/GiB, 50 GiB free, 30 d retention included), Artifact Registry. Fixed-charge items flagged out of scope: load balancer, min-instances >= 1, Ambient sidecar, CUD, Chrome Enterprise Premium IAP features, VPC connector. Estimate: 0 USD fixed.
- IAP: GA 2026-03-13; org-less setup via console (External consent screen, auto-generated OAuth client); users added by IAM binding, no redeploy; lock-down `--no-allow-unauthenticated --iap`, only IAP service agent holds run.invoker.

## Open risks
1. Stray allUsers grant would allow header forgery. 2. Unconfirmed which identity headers reach the container with IAP directly on Cloud Run (AT-4 real-account check; fallback load balancer breaks cost rule). 3. External consent screen behaviour for outside Gmail users unverified (AT-3). 4. Scope of "customizing IAP" paid feature unclear (AT-6 billing check). 5. Revocation latency, cookie SameSite, session expiry unverified. 6. Budget alert and networking pricing not read. 7. Shared Anthropic workspace consequences. 8. T1-T5 tiers not in repo; P1-P5 proposed instead.

## Verdict
Design revised; awaiting H-D7 sign-off. Decisions D-10 to D-13 for the human.
