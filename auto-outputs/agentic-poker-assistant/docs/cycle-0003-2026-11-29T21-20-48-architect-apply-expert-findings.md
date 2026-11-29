# Cycle 3 - architect - apply expert findings to DESIGN.md

Delegation: apply the poker-domain-expert's 5 findings to docs/DESIGN.md (skills: design-doc-template, stats-table-spec, answer-format, quality-gate-protocol, phase-dod).

Report summary:
- combos table now has suited/offsuit/total_combos/probability (3458 rows), accepts "AK" input; validation 8a added.
- pot_odds returns pot_after_bet; required_equity echoes pot_after_bet, call, total_pot.
- Output gate scans string fields of tool results; "N-card" exemptions; tests added.
- Guardrail gains an `override` subtype checked before `just_guess` (ADV-006); ADV-002 scoring note added.
- New ADR-9 (tools echo derived numbers; gate scans string fields). Residual risk accepted: coincidental number in a tool-result string.
- Remaining: STAT-006 source_table names a tool, harness must accept tool names; override regexes need tuning in Build.

Verdict: findings applied, DESIGN.md draft ready for sign-off. No gate run (design doc).
