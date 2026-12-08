# Cycle 26 - architect: doc updates and conformance review

Delegation: update DESIGN, PRD, TEST_PLAN for A14/A15, then review the code.

Report:
- DESIGN: sections 4.1, 4.7, 4.8, 7; ADR-8 amendment (A14-3); new ADR-21 (live_play_policy and tool-text exemption).
- PRD: D1 non-goal, FR-28, FR-31, FR-32, 4.1.1, AC-25. TEST_PLAN: A10 paragraph, new section 17.
- Review verdict: approved. D1 and D2 cannot be broken by warn mode.
- Advisories: scoring.find_leak lacks the tool-result exemption (latent mismatch); _tool_shingles exempts echoed args; warning only on classifier-marked live turns; trace class change for live+just-guess; assert in prompt builder.
