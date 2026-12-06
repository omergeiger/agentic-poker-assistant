# Cycle 6 - architect - increment 2 conformance review

**Delegation:** review increment 2 against DESIGN.md; rule on the developer's 8 gaps.

**Report:** verdict **changes-needed**. No code defects; 312 tests pass; stub check clean. Edited DESIGN.md only (layout, 4.2, hvr paragraph, section 10 wording, new ADR-12 with 8 rulings; all 8 gaps accepted).

Required changes (back to developer next cycle):
1. Tighten test_hvr_monte_carlo_is_deterministic_and_close_to_exact tolerance from 0.01 to about 0.005.
2. Add test: 3-combo villain preflop MC matches the average of three exact hvh runs.
3. Add test: hvr AsKs vs all 1,225 combos matches preflop_vs_random AKs within 0.5 pp.
4. Add tests/test_tools_envelope.py (to_fraction/to_int rejection cases, tool_source rendering).
5. Poker-domain-expert reviews data/concepts/concepts.yaml; update header comment to "reviewed by poker-domain-expert".

Increment 4 notes: gate compares source tags by table name only; error_pp matched by absolute value. Nits: fmt_pp(-0.001) gives "-0.00 pp".

**Gate evidence:** QA gates not yet run for this increment (blocked on the changes above).
