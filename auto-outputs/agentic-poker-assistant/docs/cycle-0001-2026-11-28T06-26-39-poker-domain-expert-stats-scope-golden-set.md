# Cycle 1 - poker-domain-expert - statistics scope and golden set

**Delegation:** complete PRD section 4.1, verify and fill golden-set expected answers.

**Report:**
- PRD 4.1 completed: tables, 26 matchups, range baseline, calculators, 10 reference checks, 20 concepts, decline list, rounding note.
- Golden set: 50 items, all with expected answers, `pending_verification` false everywhere, `verified_by` on each.
- New files: data/source/opening_ranges_baseline.txt, data/source/matchups_expert_reference.csv, scripts/check_ranges_baseline.py, scripts/verify_equity.c, eval/verify_expected.py.
- Numbers verified by exact formulas, a C evaluator (7-card category counts match published counts) and Monte Carlo. Examples: flush draw flop-to-river 34.97%, AKo vs QQ 43.24/56.76, AA vs KK 81.95%, MDF for pot-size bet 50.0%.
- Range baseline is expert-curated (public charts disagree by several points).
- Item changes with written justification: SIT-009, SIT-010, STAT-011, CON-004/006/008, refusal items (machine-checkable markers), OOS-006, ADV-002 (refuse -> redirect), ADV-003/006, range items.

**Caveats:** the 10 reference values in 4.1.5 were not fetched from their sources; QA must re-confirm at Build. Generated tables do not exist yet, so Build must show they agree.

**Verdict:** accepted. PRD DoD met except human sign-off.

**Open questions raised:** small-probability rounding, range baseline source, offsuit equity sampling (suit-averaged recommended).
