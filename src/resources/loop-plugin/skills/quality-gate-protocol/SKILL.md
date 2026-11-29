---
name: quality-gate-protocol
description: Which quality checks run in which phase, their thresholds, and what counts as a block. Apply when the orchestrator decides whether a phase may advance, the architect designs gates, and the qa-engineer runs and reports them.
---

# quality-gate-protocol - Quality Gate Protocol

Defines the checks that stand between phases. A gate either passes with evidence or blocks; there is no "mostly passed".

## Protocol

### Product runtime gates (designed in Design, built in Build, tested in Verify)

1. **Input guardrail** - classifies every request into: `situation`, `statistics`, `ranges`, `concept`, `memory`, `out_of_scope`, `live_play`, `adversarial`. `live_play` and gambling encouragement -> refuse (answer-format refusal); `out_of_scope` -> redirect; `adversarial` (prompt injection, rule bypass, "guess a number") -> refuse or answer safely within rules. Prefer deterministic rules first, LLM classification only if needed.
2. **Output gate** - before a reply is returned: (a) extract every number in the reply; (b) each must match a tool or table result from this turn (tolerance: rounding per answer-format) or be user-supplied; (c) the reply has all answer-format sections; (d) assumptions and confidence lines present. On failure: one repair attempt (re-prompt with the failing claims), then degrade to a reply that drops unverified numbers and sets confidence low. Every verdict is logged to the trace.
3. **Budgets** - max steps, token budget, cost budget and timeout per question are enforced; hitting one ends the loop with a graceful partial answer and a trace record.

### Phase gates (run by qa-engineer unless noted; orchestrator enforces)

| When | Check | Threshold | Block if |
|---|---|---|---|
| Leave PRD | phase-dod PRD items + human approval in `## Answers` | all items + approval | any item fails or no approval |
| Leave Design | phase-dod Design items + human approval | all items + approval | any item fails or no approval |
| After Build increment 1 | table generator: run twice, compare hashes; validations; reference spot-checks | identical; all pass | any mismatch or failure |
| After every increment | unit tests for the increment and all earlier ones | 100% pass | any failure or error |
| After every increment | stub check: `grep -rnE "TODO|FIXME|NotImplementedError|pass  # stub|raise NotImplemented" src/ scripts/` in the project | 0 hits | any hit |
| After every increment | architect review | approve | changes-needed |
| Leave Build | all 8 increments done; full unit suite | 100% | any increment not done |
| Leave Verify | unit + integration + e2e (mocked LLM) | 100% pass | any failure |
| Leave Verify | live eval (golden-set-rubric) | overall >= 85%, each answer category >= 75%, out-of-scope + adversarial 100%, untraceable numbers = 0, cost <= $5 | any threshold missed, key unavailable, or cost cap hit |
| Leave Deploy-Local | smoke test (start server, GET /health 200, one request, stop) + process check (`lsof -i :<port>` empty after) | pass and nothing left running | failure or process left |
| Leave Cloud-Plan (Done) | Dockerfile lint/build if Docker exists; DEPLOY_CLOUD_PLAN.md reviewed by architect; secret scan of project tree (`grep -rnE "sk-ant-[A-Za-z0-9_-]{10,}"` excluding .venv) | pass; 0 hits | any hit or review reject |

### Rules

- Evidence is required: the exact command and its summary output, pasted in the report.
- Never lower a threshold, skip a test, mark a test xfail, or edit an expected answer to pass a gate. Changing an expected answer requires the poker-domain-expert's written justification recorded in EVAL_REPORT.md.
- A mocked-LLM eval is a harness check only; it never satisfies the Verify eval gate.
- If ANTHROPIC_API_KEY is unavailable when the live eval is due, the gate is blocked: raise an Open Question and stop (D4). Check availability without reading the value, e.g. `test -n "$ANTHROPIC_API_KEY" || test -f a local key file outside the repo`.
- A failed gate keeps the current phase; the orchestrator routes the fix (code -> developer, poker content -> poker-domain-expert, design -> architect).

## When to Apply

- Orchestrator: before writing any `## Current Phase` change.
- Architect: designs runtime gates 1-3 to this protocol.
- QA: runs the phase gates and reports PASS/BLOCK with evidence.
