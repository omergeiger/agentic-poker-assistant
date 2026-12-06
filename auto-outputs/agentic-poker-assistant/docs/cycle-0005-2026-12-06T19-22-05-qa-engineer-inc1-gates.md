# Cycle 5 - qa-engineer - increment 1 gates

**Delegation:** run increment 1 gates, confirm REFERENCES sources.

**Verdict: blocked on R-3/R-4 only (later cleared by the expert, see the poker-domain-expert doc).**

**Gate evidence:** U-1 113/113 pass; S-1 stub grep 0 hits; G-T1 reproducibility: two regenerations byte-identical to each other and to committed tables (manifests differ only in generated_at); G-T2 10/10 validation; G-T4 expert cross-check 26 matchups within 1e-4; G-T3 mutation (AA equity +0.1) caught, exit 1; G-T5 golden numbers pass. References: 21/21 values, 10 refs; items 5, 6, 7, 8, 9, 10 recomputed from first principles.

**Source confirmation:** items 5, 6 verified (Wikipedia Poker probability); 7, 8 partial (rounded published, exact recomputed); 9, 10 recomputed; 1, 2 corroborated only (deucescracked.com within tolerance); 3, 4 unverified at the time.

**Files changed:** data/tables/REFERENCES.md (retrieved fields), docs/TEST_PLAN.md section 14. No servers started; key not read.
