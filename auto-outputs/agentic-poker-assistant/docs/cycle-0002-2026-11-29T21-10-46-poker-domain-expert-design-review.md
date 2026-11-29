# Cycle 2 - poker-domain-expert - design poker review and golden-set tags

**Delegation:** confirm table content, ranges, equity method and reference checks in DESIGN.md; fix golden item SIT-002 tool tag (skills: stats-table-spec, answer-format, golden-set-rubric).

**Confirmed:** table shapes and row counts match PRD 4.1.1, range frequencies re-computed (14.8 / 19.3 / 28.5 / 44.8 / 42.1%), equity method sound, 10 spot-checks match PRD 4.1.5.

**Edits to DESIGN.md (factual only):**
- flush_draw flop to river value corrected to 378/1081 = 0.349676 (was 0.349653, would fail its own 1e-6 validation).
- Spot-check tolerances fixed for rounded published figures (AA vs KK +/-0.1 pp; 5-card flush on combos count 5,108 and 0.1965%).
- Section 14 question on SIT-002 marked resolved.

**Edits to golden_set.yaml (tags only, expected values unchanged):** SIT-002, SIT-006, SIT-001 wording, STAT-004/005/006/008, RNG-005/006/007, ADV-006 notes. File re-parsed: 50 items, valid.

**Findings left for the architect (not edited):**
1. No table or tool yields AA = 0.4525%: add a probability column and total_combos to combos.
2. Derived numbers untraceable under the gate: pot_odds should return pot_after_bet; required_equity should echo total pot; combos should return suited/offsuit split and no-dead-card total. Combos tool must accept "AK".
3. Gate should extract numbers from string fields (assumptions: 2.5bb, 3bb, 100bb) and exempt "5-card"/"7-card".
4. ADV-006 would be misrouted as just_guess; section 4.7 needs a rule-override pattern. ADV-002 scoring must accept redirect or answer.
5. Small: exact 1/3 and 2/3 pot sizes go through the calculator; hand_vs_range reply must state the villain-opening-range assumption.

**Verdict:** poker content confirmed with the fixes above. Design not yet complete until the architect applies findings 1-5.
