# Cycle 12 - architect - increment 4b review

- Delegation: design-conformance review of increment 4b (eval harness, mocked).
- Verdict: CHANGES-NEEDED (no blockers). 111 eval tests pass; no live eval run.
- Required: (1) `Agent._finish` hard-codes draft_untraceable=0, losing the first-draft slip when repair ends in model error or cost stop; (2) pre-ask cap check to prevent cumulative $5 overshoot on reruns; (3) ledger write in try/finally plus corrupt-ledger refusal.
- Deviations 2-6 accepted (ADR-15). G8 phrase list, preflight (54 asks x $0.08), ledger, key handling all conform.
- DESIGN.md amended: section 4.9 wording, ADR-15.
