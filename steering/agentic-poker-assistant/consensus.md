## Last Updated
2026-12-06T19:31:06Z

## Current Phase
Build

## What We Did This Cycle
- Developer implemented increment 2 (calculation tools): 8 lookup tools, 8 calculators, concept_note, 2 local helpers, `hvr` added to equity_core.c, 20-concept file. 312/312 unit tests pass (113 prior + 199 new), stub grep clean, tables unchanged.
- Architect reviewed increment 2: verdict changes-needed (no code defects). Accepted all 8 developer gaps in new ADR-12 and amended DESIGN.md (layout, section 4.2, section 10).
- Required changes before closing: tighten the hvr Monte Carlo test tolerance to about 0.005; add a 3-combo MC vs exact-average test; add an AsKs vs all-combos vs preflop_vs_random test (0.5 pp); add tests/test_tools_envelope.py; poker-domain-expert review of concepts.yaml.
- QA gates not run this cycle (increment is not yet clean).
- Acknowledged directives: D1, D2, D3, D4, D5, D6, D7, D8, D9, D10, D11, A1-A7

## Key Decisions
- Increment 2 stays in-progress: changes-needed sends it back to the developer (per the Build rule), no skipping ahead to increment 3.
- Preflop hand_vs_range uses fixed-seed Monte Carlo (seed 20260101, 200k trials) with std_error and "about" labeling (ADR-12); boards of 3+ cards are exact.
- Source tags for multi-row results use `*`; the increment 4 gate compares tags by table name only and matches error_pp by absolute value.
- concepts.yaml content is owned by the poker-domain-expert, so it needs expert review before the increment closes.

## Next Action
Increment 2 rework: delegate to developer for the 4 test changes (tolerance, 2 new MC checks, test_tools_envelope.py), then poker-domain-expert to review data/concepts/concepts.yaml, then qa-engineer to run the increment 2 gates (and architect re-check if QA or the developer find anything). Do not start increment 3 until increment 2 is reviewed and green.

## Team State
Phase gates:
- PRD sign-off: approved (A1)
- Design sign-off: approved after changes (A7), changes applied cycle 4

Doc maturity (none / draft / reviewed / final):
- PRD.md: final
- DESIGN.md: final (amended cycle 6: ADR-12, layout, section 4.2, section 10)
- TEST_PLAN.md: reviewed (section 14 evidence log added cycle 5)
- EVAL_REPORT.md: none
- DEPLOY_LOCAL.md: none
- DEPLOY_CLOUD_PLAN.md: none
- golden_set.yaml: reviewed (50 items)

Build increments (todo / in-progress / reviewed / done):
1. tables + generation + validation: done
2. calculation tools: in-progress (implemented, architect changes-needed, rework pending)
3. agent loop (mocked LLM): todo
4. guardrail + output gate: todo
5. memory (in-session + post-session): todo
6. MCP client: todo
7. terminal client: todo
8. HTTP API + /health: todo

Tests: unit 312/312 (developer-reported; not yet QA-verified), integration 0/0, e2e 0/0
Last eval: not run (overall -, situations -, statistics -, ranges -, concepts -, out-of-scope -, adversarial -, untraceable numbers -, cost -); cumulative live spend $0.00
ANTHROPIC_API_KEY available: unknown (QA checks at Verify; not checked this cycle)
Blockers: none

## Open Questions
(none)
