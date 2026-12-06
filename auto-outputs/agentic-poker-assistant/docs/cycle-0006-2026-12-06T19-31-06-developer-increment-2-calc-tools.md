# Cycle 6 - developer - increment 2 (calculation tools)

**Delegation:** implement increment 2 per DESIGN.md and TEST_PLAN.md (skills: answer-format, stats-table-spec, quality-gate-protocol, phase-dod).

**Report:** done. 312/312 unit tests pass (113 from increment 1 + 199 new). Stub grep: 0 hits. Tables unchanged. No servers started, nothing committed.
- New: cards.py, render.py, tools/{envelope,tables,calc,concepts,local,registry}.py, data/concepts/concepts.yaml (20 concepts), 8 test files.
- Modified: native/equity_core.c (new `hvr` subcommand), tests/conftest.py.
- Hand-verified values: pot_odds, required_equity, combos (AA 6/1326, AK 16, AK with ace held 12), hand_vs_hand AKo vs QQ within 1e-4 of 0.432423 (about 2.8 s).
- 8 design gaps raised for architect ruling (hvr, class inputs, 35.0% display, error_pp display, envelope.py, multi-row source tags, concepts content authorship, weak preflop MC oracle).

**Verdict:** self-reported done, pending architect review.
