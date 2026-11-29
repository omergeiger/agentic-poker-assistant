---
name: phase-dod
description: Definition of done for each phase (PRD, Design, Build, Verify, Deploy-Local, Cloud-Plan). Apply when any sub-agent self-checks its phase work before reporting, and when the orchestrator decides whether to request sign-off or advance the phase.
---

# phase-dod - Definition of Done per Phase

A phase is done only when every item below is true and evidenced. This list does not change between cycles; the human changes it via human_directives.md.

## Definitions of Done

### PRD
- [ ] `docs/PRD.md` has all sections of the prd-template; Status is `in-review`.
- [ ] Every FR is testable; every AC maps to an FR/NFR and a verification method.
- [ ] All 7 required product components and all 4 query types are covered by FRs.
- [ ] Non-goals and safety section encode D1.
- [ ] `eval/golden_set.yaml` question list exists with the full category mix (>= 48 items), expected behavior on each; expected numbers may be `pending_verification`.
- [ ] PRD open questions are resolved or raised to the human.
- [ ] Orchestrator has raised the sign-off Open Question; the human has written approval in `## Answers`. Only then: Status `approved`, phase -> Design.

### Design
- [ ] `docs/DESIGN.md` has all sections of the design-doc-template; Mermaid diagram present; Status `in-review`.
- [ ] MCP ADR compares >= 3 real candidates with maintenance evidence and picks exactly one.
- [ ] Table schemas and generation method meet stats-table-spec; poker-domain-expert has confirmed table content, ranges source and references.
- [ ] Per-question token and cost budgets keep a 48-item live eval under $5.
- [ ] `docs/TEST_PLAN.md` drafted by QA, mapped to PRD ACs.
- [ ] 8-increment build plan with tests per increment.
- [ ] Sign-off Open Question raised; human approval in `## Answers`. Only then: Status `approved`, phase -> Build.

### Build
- [ ] All 8 increments implemented, architect-approved, unit tests green (evidence per increment in Team State).
- [ ] Tables generated, reproducible (identical hashes over two runs), validations and reference spot-checks pass; MANIFEST.json and REFERENCES.md present.
- [ ] Stub check: 0 hits.
- [ ] Golden-set expected numbers verified against tables; no `pending_verification` left.
- [ ] Tests run without ANTHROPIC_API_KEY (mocked LLM).

### Verify
- [ ] Unit, integration and e2e suites 100% pass (mocked LLM), evidence in TEST_PLAN.md or EVAL_REPORT.md.
- [ ] Live eval passes every golden-set-rubric threshold; cost <= $5; `docs/EVAL_REPORT.md` written.
- [ ] Poker-domain-expert reviewed all failed/partial items.

### Deploy-Local
- [ ] Setup script and one-command start work from a clean clone on macOS.
- [ ] Smoke test starts the HTTP server, gets 200 from /health and a valid reply from one request, stops it; no process left on the port.
- [ ] `docs/DEPLOY_LOCAL.md` and `README.md` (one-command start, key setup per D4, memory view/wipe, tests, eval).
- [ ] `.env.example` committed; `.env` in the project `.gitignore`.

### Cloud-Plan
- [ ] `Dockerfile` (non-root, runtime-provided key, healthcheck); built locally only if Docker is installed; nothing pushed.
- [ ] `docs/DEPLOY_CLOUD_PLAN.md`: target options compared, secrets, memory-store persistence, observability, scaling, cost estimate, rollout and rollback. No resources created (D5).
- [ ] Architect review approved; secret scan 0 hits.
- [ ] Orchestrator writes `## Loop Signal: done`.

## When to Apply

- Every sub-agent: self-check against its phase's list before reporting done, and report each item pass/fail.
- Orchestrator: advance `## Current Phase` only when every item of the current phase passes; for PRD and Design, also require the human's approval line.
