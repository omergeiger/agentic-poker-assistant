# Cycle 10 - architect - increment 4 review

Verdict: CHANGES-NEEDED (suite 606 passed, stub grep clean).
Required: (1) out_of_scope canned redirect shares an 8-word shingle with the system prompt, so the gate flags a false leak; add a test over all canned replies. (2) live-play recall gaps (present-tense "playing a hand now", "hand in progress", "playing live", "as they happen").
Rulings: all six developer deviations accepted (ADR-14). Eval harness split into new increment 4b, to land before increment 5. DESIGN.md and TEST_PLAN.md amended (rows 41-44).
