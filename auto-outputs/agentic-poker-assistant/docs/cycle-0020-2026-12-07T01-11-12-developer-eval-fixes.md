# Cycle 20 - developer - code-side fixes from eval review

Done: prompt rewording, gate leak/untraceable exemptions, em-dash escapes, tool display constants (deck_size, total_hands, total_combos), error_pp 1 decimal, concept aliases, cost projection with cache rate, sanitized 400 body logging plus message sanitizing, live-play past-tense allow rule, a|b alternatives in required_elements.
Gates (mocked): unit 1022 pass, integration+e2e 34 pass, smoke PASS, 0 em dashes.
Deviation: error_pp now 1 decimal vs DESIGN 4.2 / PRD 4.1.1 (2 decimals); architect to amend.
Uncertain: cause of 400 unproven; next live run records the body. No D12 guard or spend file touched. No processes left.
