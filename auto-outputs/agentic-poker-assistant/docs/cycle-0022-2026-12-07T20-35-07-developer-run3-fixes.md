# Cycle 22 - developer: mocked fixes before run 3

Delegation: SIT-002 pot construction, wording prompts, harness __main__ guard, per the expert review.

Report: prompts.py (pot rule and worked example, wording rules), tools/calc.py (pot_note, required_equity and pot_odds labels), tools/tables.py (outs_label), evalkit/harness.py (__main__ guard), new tests/test_cycle22_wording.py (25 tests). Golden set untouched. Full suite 1109 passed, 1 failed (stale ledger test, out of the developer's scope); smoke PASS; no leftover processes; no live calls.
