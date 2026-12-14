---
name: design-doc-template
description: DESIGN.md template plus the ADR format for key choices (including the required MCP comparison). Apply when the architect writes or revises docs/DESIGN.md, and when any role records an architecture decision.
---

# design-doc-template - Design Doc and ADR Template

Fixes the structure of `docs/DESIGN.md` and the ADR format so every required component has a concrete, minimal design and every key choice has a recorded rationale.

## Template

Write `projects/<active_project>/docs/DESIGN.md` with these sections, in order:

~~~markdown
# DESIGN - Poker Study Assistant Agent

Status: draft | in-review | approved
Last revised: <cycle number>
PRD version reviewed: <PRD "Last revised" value>

## 1. Overview
<one paragraph; link to PRD FR ids this design satisfies>

## 2. Architecture Diagram
```mermaid
flowchart LR
  %% CLI and HTTP API -> agent core -> guardrail -> loop (LLM + tools + MCP) -> output gate -> reply
  %% memory (session + store), tables, trace log
```

## 3. Request Data Flow
Numbered steps for one request, from input to reply: guardrail, memory load, plan, tool calls,
observe, self-check, output gate, trace write, memory update.

## 4. Components
One subsection per component. For each: responsibility, interface (function signatures or
endpoints), data it reads and writes, failure behavior, the tests that prove it works.
4.1 Agent loop (model, system prompt, max steps, token budget, cost budget, timeout)
4.2 Tools (table lookups and deterministic calculators: name, input schema, output, source tag)
4.3 MCP connection (the one chosen server; what the agent uses it for)
4.4 In-session memory (hand context across turns, rolling summary trigger and method)
4.5 Post-session memory (extraction at session end, store format and location, load at start, view, wipe)
4.6 Self-management (planning, tool choice, number self-check, retry and degrade, structured trace)
4.7 Input guardrail (classes, block or redirect rules, live-play refusal)
4.8 Output gate (numeric-claim check against tool results and tables, format check, assumptions and confidence line)
4.9 Eval harness (golden-set runner, scoring, mocked and live modes, cost tracking)
4.10 Interfaces (terminal chat client; HTTP API endpoints including GET /health)

## 5. Statistics Tables
Schemas, generation method, validation checks and reference spot-checks (per stats-table-spec).

## 6. Tech Stack and Dependencies
Each dependency with why the standard library is not enough (D3). Python version.

## 7. Configuration
| Key | Env var | Default | Purpose |  (model name, budgets, paths, ports, log level)
Secrets: ANTHROPIC_API_KEY from env, else a local key file outside the repo (POKER_ASSISTANT_KEY_FILE); passed explicitly
to the client; never written to os.environ or files.

## 8. Observability
Trace record schema (JSON lines: timestamp, session id, step, type, tool, args, result summary,
tokens, cost, latency, gate verdicts), where traces are written, how to read them.

## 9. Testing Strategy
Mocked LLM design; unit, integration, e2e, eval levels; mapping to the PRD ACs.

## 10. Build Increment Plan
The 8 increments (tables; calculation tools; agent loop with mocked LLM; guardrail and output gate;
memory; MCP client; terminal client; HTTP API), each with scope and the tests it ships with.

## 11. Local Run Plan
Setup, start commands, smoke test.

## 12. Cloud Plan Outline (iteration 2)
Short outline; devops-engineer expands it in DEPLOY_CLOUD_PLAN.md.

## 13. Architecture Decision Records
ADR-1 ... ADR-n (format below). ADR for the MCP choice is required.

## 14. Open Questions
~~~

### ADR format

```markdown
### ADR-<n>: <decision title>
- Status: proposed | accepted | superseded by ADR-<m>
- Context: <the forces and constraints, incl. relevant directives>
- Options considered: <at least 2; for the MCP ADR at least 3>
- Decision: <the choice>
- Consequences: <what gets easier, what gets harder, follow-ups>
```

### Required MCP comparison (inside the MCP ADR)

| Candidate | What it gives this product | Maintained (evidence: last release or commit date, link) | Runs locally | Needs paid key | Footprint / deps | Score 1-5 |

At least 3 real, existing candidates. The decision must name exactly one and explain why it genuinely helps the product (not added for show). Record how it is launched locally.

Required ADRs at minimum: MCP choice, table storage (CSV, SQLite or both), equity calculation method (enumeration vs fixed-seed Monte Carlo, evaluator library or own), memory store format, HTTP framework (or stdlib).

## When to Apply

- The architect applies it on every DESIGN.md write or revision and on any architecture change in Build (new or superseding ADR).
- Compliant: all 14 sections present, the Mermaid diagram renders, every PRD FR is referenced by at least one component, the MCP ADR has 3+ candidates with maintenance evidence, and no component is described as "later" or "stub".
