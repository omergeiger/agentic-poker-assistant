# Cycle 5 - poker-domain-expert - references 3 and 4

**Delegation:** supply a citable source or independent provenance for AKo vs QQ and AA vs KK.

**Result:** R-3 and R-4 marked verified via independent exact enumeration (throwaway C program in /tmp, own 7-card evaluator, all suit pairings x 1,712,304 boards). AKo vs QQ 0.432423 / 0.567577 (72 pairings); AA vs KK 0.819461 / 0.180539 (36 pairings). Both match the table to 6 decimals.

**Corroboration:** pokerstrategy.com/strategy/1776 prints AK 43.242 / QQ 56.758 (matches). pokerskill.com/blog/aa-vs-kk suit-specific figures weight to 81.72% win vs 81.7147% enumerated (brackets, not printed).

**Values/tolerances:** unchanged (item 3: 0.43/0.57 +-0.01; item 4: 0.819/0.181 +-0.001). Optional tightening to 1e-4 offered, not applied.

**Files changed:** data/tables/REFERENCES.md, docs/TEST_PLAN.md (sections 4, 14). Enumeration script not kept in the repo.
