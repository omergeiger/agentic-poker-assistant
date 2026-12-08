# Cycle 27 - developer - A16 delivered-only untraceable gate

Delegation: implement A16 (gate counts delivered untraceable numbers only; repaired draft-level numbers tracked as draft_untraceable_count) with mocked tests; re-score run 7 from stored traces, no API calls.

Report: scoring.py and harness.py updated (delivered and draft counted separately, old max() removed); new evalkit/rescore.py; tests added (repaired draft does not fail gate; delivered untraceable still fails, D2); tests/test_rescore_a16.py. Full mocked suite 1237/1237. No processes left, no API calls, golden set and spend file untouched.

Re-score of run 7: all categories 100, overall 100, delivered untraceable 0, draft untraceable 1 (SIT-001), gate PASS. Limit: traces lack delivered text, so only the untraceable rule was re-applied; stored per-item scores derived from the EVAL_REPORT run 7 section.
