# Cycle 1 - product-manager - PRD draft

**Delegation:** draft docs/PRD.md per prd-template, plus a first golden set.

**Report:**
- PRD.md written: 12 sections, 39 FRs, 13 NFRs, 37 ACs. Every AC maps to FRs/NFRs and a test level or golden category. D1-D10 encoded.
- eval/golden_set.yaml: 50 items (10 situation, 11 statistics, 8 ranges, 8 concept, 6 out_of_scope, 7 adversarial). Valid YAML, all pending verification at that point.
- Section 4.1 left as a placeholder for the poker-domain-expert. No poker numbers invented.
- Working per-question cost target: $0.08; full live run capped at $5.

**Gate evidence:** PRD DoD self-check passed except human approval. Files confirmed on disk by orchestrator (golden set count 50).

**Verdict:** accepted. Hand off to poker-domain-expert.

**Open questions raised:** MCP server purpose (architect to decide in ADR), memory store format (architect), PRD sign-off.
