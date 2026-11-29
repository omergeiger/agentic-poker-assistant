# Cycle 2 - architect - DESIGN.md

**Delegation:** write docs/DESIGN.md from the approved PRD (skills: design-doc-template, stats-table-spec, answer-format, quality-gate-protocol, phase-dod).

**Report summary:** DESIGN.md written (14 sections, Mermaid diagram, 8 ADRs), status in-review.
- ADR-1: MCP server is @modelcontextprotocol/server-memory 2.2.2 over local stdio, the single MCP connection and the store for post-session memory. Compared against filesystem, sequential-thinking, mcp-server-sqlite and mcp-server-fetch. No escalation needed.
- ADR-2 CSV tables only; ADR-3 own C evaluator (equity_core) with scripts/verify_equity.c as the independent reference; ADR-4 memory format; ADR-5 stdlib HTTP; ADR-6 rule-based guardrail (refusals are canned, $0); ADR-7 precision rule (2 decimals below 1%); ADR-8 per-question cap $0.09, 50 items at most $4.50, harness aborts above $4.50.
- Secrets per D4/D9: env var then secrets file, explicit Anthropic(api_key=...), never into os.environ.
- 8 Build increments mapped with tests; FR traceability table in 4.11.

**Gate evidence:** Design DoD self-check passes except: expert confirmation (done same cycle, see poker-domain-expert doc), TEST_PLAN.md (pending), human sign-off (not yet requested).

**Verdict:** draft complete, follow-up revision needed for expert findings.
