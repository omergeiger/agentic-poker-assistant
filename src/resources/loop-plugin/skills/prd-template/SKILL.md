---
name: prd-template
description: PRD template for the poker study assistant. Apply when the product-manager writes or revises docs/PRD.md, and when the orchestrator checks the PRD against its definition of done.
---

# prd-template - PRD Template

Fixes the structure of `docs/PRD.md` so requirements stay numbered, traceable and testable across cycles.

## Template

Write `projects/<active_project>/docs/PRD.md` with exactly these sections, in this order. Keep IDs stable once assigned; never renumber. Mark removed items `(withdrawn)` instead of deleting them.

```markdown
# PRD - Poker Study Assistant Agent

Status: draft | in-review | approved (approved only after the human signs off)
Last revised: <cycle number>

## 1. Problem and Vision
<2-4 sentences: who struggles with what, and what the assistant changes. State it is a study and training tool.>

## 2. Users and Personas
<2-3 personas: name, skill level, game type and stakes, what they ask, what success looks like for them.>

## 3. Use Cases
UC-1 ... UC-n. Group by query type and give one concrete example question each:
- Hand situations (position, stacks, action, board)
- Statistics (hand and board odds, outs and equity, pot odds, combinatorics)
- Preflop ranges by position (6-max, 100bb cash)
- Textbook actions and concepts
- Memory (view, wipe, preferences carried to next session)
- Out-of-scope and refused requests (incl. live real-money play)

## 4. Scope and Non-Goals
In scope: <bullets>
Non-goals: <bullets; must include real-time assistance during live real-money play, solver-grade GTO outputs, multi-user accounts, cloud deployment in iteration 1>

## 5. Functional Requirements
FR-1 ... FR-n. One testable statement each ("The agent shall ..."). Must cover every required component:
agent loop with bounds, tools over tables, deterministic calculators, exactly one MCP connection,
in-session memory, post-session memory with view/wipe, self-management (plan, tool choice,
self-check, retry/degrade, trace), input guardrail, output gate, eval gate, CLI, HTTP API with /health,
answer format, responsible-gambling note.

## 6. Non-Functional Requirements
NFR-1 ... NFR-n: latency target per answer, max steps, token and cost budget per question,
timeout, reproducibility of tables, local-only run, secrets handling (env var or
a local key file outside the repo), Python 3.11+, configurable model, minimum dependencies.

## 7. Safety and Responsible Gambling
Refusal policy (live play, gambling encouragement), where the responsible-gambling note appears,
how adversarial prompts are handled.

## 8. Acceptance Criteria
| AC | Criterion (measurable) | Covers FR/NFR | Verified by (test level or golden category) |

## 9. Success Metrics
Eval gate thresholds (overall >= 85%, each answer category >= 75%, out-of-scope and adversarial 100%,
zero untraceable numbers), plus 2-4 product metrics for later iterations.

## 10. Golden Set Plan
Category mix and counts (see golden-set-rubric), owners, link to eval/golden_set.yaml.

## 11. Risks and Assumptions
| Risk | Likelihood | Impact | Mitigation |

## 12. Open Questions
Numbered, each with 2-3 candidate answers. Empty when approved.
```

## When to Apply

- The product-manager applies it on every PRD write or revision; the poker-domain-expert follows it when contributing poker sections.
- Compliant: all 12 sections present, every FR is testable, every AC maps to an FR/NFR and a verification method, and the non-goals include the D1 live-play refusal.
