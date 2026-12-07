# Cycle 23 - developer - run-3 failure fixes

Delegation: fix SIT-002, SIT-004, SIT-008, SIT-009, STAT-010 in the product, mocked tests only, golden set locked.

Report: gate.py now treats pocket-pair names (22-99, ranges, lists) as hands, not numbers, keeping A12 quantity-word blocking; user_rank_numbers() allows ranks the user typed (narrow loosening); lookup_pot_odds display gains bet_size; update_hand_state tool description and system prompt reworded (set mining / implied odds, pot odds / required equity, no text before tool calls, quote bet_size). 41 new tests in tests/test_cycle23_draft_fixes.py.

Gate evidence: 1151 passed (1110 + 41); no TODO/stub hits. No live calls, no servers.
Verdict: done; live effect unconfirmed until run 4.
Note raised: harness counts draft untraceable numbers per occurrence, so the zero gate is sensitive to model variance (scoring rule, locked by A13).
