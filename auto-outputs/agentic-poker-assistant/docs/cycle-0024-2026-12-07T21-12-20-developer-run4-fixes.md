# Cycle 24 - developer - run-4 fixes

Delegation: fix run-4 failures (STAT-007 large-number split, SIT-010, SIT-008 prompt leak, CON-003, CON-007) in product code, mocked tests only, golden set locked (A13).

Report:
- gate.py: thousands-grouped numbers (comma, apostrophe, underscore, NBSP, thin space, dot groups) are one token; the "a N" rank exemption no longer leaves ",000,000" behind.
- prompts.py: Answer line names board texture; equity only from hand_vs_hand/hand_vs_range this turn; prompt-leak phrase removed (draw_prob args moved to tool description); section names used once, in order; concept questions start with concept_note.
- registry.py draw_prob description; concepts.yaml blockers note ("combinations (combos)").
- tests/test_cycle24_fixes.py: 19 new tests.

Gate evidence: full suite 1170 passed; smoke PASS (port 8787 free); 0 stub hits. Verdict: done, live confirmation needed.
