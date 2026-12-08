## Last Updated
2026-12-08T06:40:31Z

## Current Phase
Cloud-Plan

## What We Did This Cycle
- Per A18 the architect verified the spike findings against the code and wrote docs/PROPOSAL_MEMORY_AND_CLOUD.md (docs only; DEPLOY_CLOUD_PLAN.md got a banner and one updated open item). PRD, DESIGN, TEST_PLAN and product code untouched; no live eval, no cloud resources, no server started.
- Findings: agent runs with no store (confirmed, but Service and CLI always open one and /memory would say "unavailable" today); only preferences reach the model (confirmed, eval unaffected); the MCP client is used only by the memory store (confirmed); `memory_backend: none` is about 9 files and 85 lines, so one small increment, not half; traces are file-only today, so Cloud Run needs a stdout sink (~15 lines); traces store question text and drafts up to 4000 chars; the API has no auth and session_id is caller-chosen, so a guessed id can continue or end another user's session.
- Acknowledged directives: A18, A17, D1, D2, D3, D4, D5, D6, D7, D9, D10, D12

## Key Decisions
- Architect recommends: switch long-term memory off for hosted use, do not remove it. Add `memory_backend: none` plus a `stdout` trace sink; local default stays `mcp`, so the MCP requirement (FR-21/AC-18) is met locally and waived for the hosted mode (AC-18 rescoped, new AC-18b).
- Hosted target: Cloud Run (stateless, IAM-required invocation, max instances 1, scale to zero, 30-day trace retention, about 0-3 USD a month hosting). Fly.io demoted to an alternative; its reason (volume for single-writer memory) is gone.
- PRD/DESIGN amendments (ADR-23, AC-37, AC-38, AC-18b) are proposed only; they need human approval and re-sign-off (D7). Prices are recalled, not verified.

## Next Action
Human answers Q-Memory. On approval: apply the PRD/DESIGN amendments, then one developer increment (memory_backend none, stdout trace sink, mocked tests), then update DEPLOY_CLOUD_PLAN.md and rerun the gates.

## Team State
Phase gates:
- PRD sign-off: approved (A1)
- Design sign-off: approved after changes (A7)

Doc maturity (none / draft / reviewed / final):
- PRD.md: final
- DESIGN.md: final
- TEST_PLAN.md: reviewed
- EVAL_REPORT.md: reviewed (runs 1-7 plus A16 re-score)
- DEPLOY_LOCAL.md: final
- DEPLOY_CLOUD_PLAN.md: reviewed (banner added, pending A18 decision)
- PROPOSAL_MEMORY_AND_CLOUD.md: draft (architect, cycle 30)
- golden_set.yaml: reviewed (50 items, locked by A13)

Build increments (todo / in-progress / reviewed / done):
1-8: done

Tests (mocked): unit+integration+e2e 1237/1237; smoke PASS (rerun cycle 28). Docker build and mock-run check PASS (cycle 29).
Last eval (live run 7, re-scored under A16): overall 100, all categories 100; delivered untraceable 0, draft untraceable 1 (tracked); cost $0.5389; cumulative live spend $3.5941 of $5.00 (remaining $1.4059).
ANTHROPIC_API_KEY available: yes via the secrets file (loader check only; value never read)
Blockers: awaiting human approval of memory/cloud plan (A18). Changes uncommitted; the loop owns git sync.

## Open Questions
Q-Memory: docs/PROPOSAL_MEMORY_AND_CLOUD.md recommends switching long-term memory off for the hosted product (not removing it) and hosting on Cloud Run. Choose:
1. (Recommended) Approve `memory_backend: none` plus the stdout trace sink, Cloud Run with 30-day trace retention, and the PRD/DESIGN amendments (ADR-23, AC-37, AC-38, AC-18b); re-sign-off follows.
2. Conservative: `memory_backend: none` only, no stdout sink. Traces stay on Cloud Run's ephemeral disk and vanish when the instance idles: simpler and more private, but no hosted observability.
3. Remove memory and the MCP integration entirely: not recommended, it invalidates signed-off requirements (FR-18 to FR-22, AC-16 to AC-19) and leaves the MCP requirement without a use.
Also answer: (a) who will use the hosted service, only you or a group (decides server-issued session ids and `live_play_policy`)? (b) is 30-day trace retention fine, or drop question text from hosted traces (about 10 more lines)?

## Loop Signal: block - awaiting human approval of memory/cloud plan
