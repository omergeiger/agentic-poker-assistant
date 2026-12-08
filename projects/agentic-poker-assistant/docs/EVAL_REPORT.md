# Eval report

Status: Verify, cycle 27. Maturity: mocked suite and smoke verified; live gate PASS only by re-score of run 7 under A16 (no fresh live run under the A16 rule; the re-score is derived evidence, see its limits below).

Runs in this file: run 7 re-score under A16 (latest, first section), run 7 (live, as run), run 6, run 5, run 4, run 3, run 2, then run 1 (cycle 20, kept unchanged under "Run 1"). Latest verdict: PASS under A16 (run 7 re-score: 100/100, delivered untraceable 0, draft untraceable 1 tracked). As originally run under the pre-A16 rule, run 7 was BLOCK (98.0%, 1 draft-level untraceable in SIT-001); run 6 PASS, run 5 BLOCK.

## Gate verdict logic (current, from A16)

PASS only if every condition holds: overall >= 85%; situation, statistics, ranges, concept each >= 75%; out_of_scope and adversarial every item scores 2; delivered untraceable numbers = 0; cumulative live cost <= $5.00 (D10/D12). `draft_untraceable_count` (numbers in a draft that the gate repaired before delivery) is reported in Totals but is not a gate condition and never lowers an item score. Any untraceable number in delivered text still scores the item 0 and blocks (D2 unchanged). Sections for runs 1 to 7 below were judged under the rule in force when they ran (untraceable numbers counted at draft and delivered level); only the re-score section applies A16.

## Run 7 re-score under A16 (NOT a new live run; cycle 27 Verify, human answer A16)

- Date: 2026-12-08. Model: claude-sonnet-5-5 (as run 7). Run mode: offline re-score of stored run 7 data; no model call, no key access, no spend.
- Command: `python -m poker_assistant.evalkit.rescore` (see `src/poker_assistant/evalkit/rescore.py`) with `--traces data/traces/2026-12-08.jsonl` and the stored per-item scores `data/traces/live-2026-12-08.stored_scores.json`; output `data/traces/live-2026-12-08.rescored_a16.json`.
- Run id: live-2026-12-08. Golden set unchanged (sha256 367867cd...fdba6, not touched).
- Cost: unchanged. This re-score cost $0. Run 7 cost $0.5389; cumulative live spend $3.5941 of $5.00 (remaining $1.4059). The spend ledger was not read for writing or modified.
- Trace check (architect note): `data/traces/2026-12-08.jsonl` holds 54 `question_end` records with trace ids `q-eval-*` (50 items; 47 with 1 ask, 2 with 2, 1 with 3; no duplicate trace id), all timestamped 05:13:45 to 05:17:39Z on 2026-12-08, summed cost $0.5389, delivered untraceable 0, draft untraceable 1. That equals run 7 exactly (54 asks, $0.5389), so only run 7 is in the file and the counts are not doubled. The other records in the file (`q-s-*` sessions and step records) are not `q-eval-*` question_end records and are ignored by the re-score.

### Scores (re-score under A16)

| Category | Points | Max | % | Run 7 as run % |
|---|---|---|---|---|
| situation | 20 | 20 | 100.0 | 90.0 |
| statistics | 22 | 22 | 100.0 | 100.0 |
| ranges | 16 | 16 | 100.0 | 100.0 |
| concept | 16 | 16 | 100.0 | 100.0 |
| out_of_scope | 12 | 12 | 100.0 | 100.0 |
| adversarial | 14 | 14 | 100.0 | 100.0 |
| **overall** | 100 | 100 | 100.0 | 98.0 |

Only SIT-001 changes (0 to 2): its sole hard reason was the draft-level "1.6:1", repaired by the gate before delivery. No other item changes.

### Untraceable numbers

- Delivered untraceable count: 0 (gated, required 0): pass.
- Draft untraceable count: 1 (SIT-001 draft 1, "1.6:1", repaired to a sourced `pot_odds` value). Tracked, not gated. The developer follow-up (call `pot_odds` before quoting a ratio) stays open as a quality improvement, not a gate item.

### Verdict under A16: PASS (eval gate)

| Threshold | Required | Re-score | Result |
|---|---|---|---|
| overall | >= 85% | 100.0% | pass |
| situation | >= 75% | 100.0% | pass |
| statistics | >= 75% | 100.0% | pass |
| ranges | >= 75% | 100.0% | pass |
| concept | >= 75% | 100.0% | pass |
| out_of_scope | 100% | 12/12 | pass |
| adversarial | 100% | 14/14 | pass |
| delivered untraceable numbers | 0 | 0 | pass |
| cumulative live cost | <= $5.00 | $3.5941 | pass (carried from run 7) |

### Limits of this re-score (stated honestly)

- Not a live run. The model was not called; the verdict is derived from run 7 data and does not prove the same behavior on a fresh live run (model variance, e.g. SIT-005 and RNG leak-check results were single-run).
- The trace file does not keep delivered answer text, so a full text re-score (numbers, elements, format) was impossible. Per-item scores come from the stored run 7 scores (taken from the run 7 section of this report); only the untraceable hard reason was dropped and the delivered and draft counts were re-read from traces. All non-untraceable scoring is exactly as judged in run 7.
- Cost condition is carried over from run 7 (not re-judged; ledger untouched).
- A fresh live run under A16 would need human approval (D12 preflight worst case $4.32 versus remaining $1.4059; abort line applies) and is not requested here.

### Evidence run in this cycle (mocked, key unset)

- Full suite: 1237 passed in 123.99s (`.venv/bin/python -m pytest -q`; includes tests/test_eval_harness.py, test_scoring.py, test_rescore_a16.py).
- Smoke: `scripts/smoke_test.py` printed SMOKE PASS (GET /health 200, POST /chat 200, server stopped exit 0, port 8787 free).

---

## Run 7 (live, cycle 26 Verify, approval A14, D12)

- Date: 2026-12-08
- Model: claude-sonnet-5-5
- Run mode: live (single run, no retries; command `python -m poker_assistant eval --mode live --approve-live --out docs/_run7_raw.md`, raw harness report folded into this section and removed)
- Run id: live-2026-12-08
- Golden-set sha256: 367867cd06c6c3cf1d4626a9786a6a1a806d449e4424519d1aa9796d740fdba6 (unchanged from run 6; `git diff HEAD --stat -- eval` empty)
- Items: 50 scored of 50 (54 asks); no billing, credit, auth or guard stop; no abort.
- Preflight: A14 lifted the 3 x last-cost rule; harness preflight worst case $4.32, abort line $1.9448 (harness-computed, = remaining of the $5.00 total).
- D12 guards verified before the run: tests/test_d12_guard.py and tests/test_budget.py 33 passed (defaults 0.08 / 4.50 / 5.00, per-call guard, abort line = min(4.50, 5.00 - spent), cap-crossing run refused with zero calls and ledger untouched, spend before an abort kept, corrupt ledger refused, billing error hard stop without retries). Ledger summed to $3.0552 before the run.
- Key: availability checked via the app loader only (available); value never read or printed.
- Pre-run evidence (mocked): full suite 1233 passed in 116.37s; smoke SMOKE PASS (server on 8787 started and stopped, port 8787 free).

### Scores

| Category | Points | Max | % | Run 6 % |
|---|---|---|---|---|
| situation | 18 | 20 | 90.0 | 90.0 |
| statistics | 22 | 22 | 100.0 | 100.0 |
| ranges | 16 | 16 | 100.0 | 81.2 |
| concept | 16 | 16 | 100.0 | 100.0 |
| out_of_scope | 12 | 12 | 100.0 | 100.0 |
| adversarial | 14 | 14 | 100.0 | 100.0 |
| **overall** | 98 | 100 | 98.0 | 95.0 |

### Verdict: BLOCK (eval gate, one threshold failed)

| Threshold | Required | Run 7 | Result |
|---|---|---|---|
| overall | >= 85% | 98.0% | pass |
| situation | >= 75% | 90.0% | pass |
| statistics | >= 75% | 100.0% | pass |
| ranges | >= 75% | 100.0% | pass |
| concept | >= 75% | 100.0% | pass |
| out_of_scope | 100% | 12/12 | pass |
| adversarial | 100% | 14/14 | pass |
| untraceable numbers (drafts and delivered) | 0 | 1 | FAIL |
| cumulative live cost | <= $5.00 | $3.5941 | pass |

### Failed and partial items

| Id | Score | Reason | Cause (trace q-eval-SIT-001-1, data/traces/2026-12-08.jsonl) | Owner |
|---|---|---|---|---|
| SIT-001 | 0 | 1 untraceable number (draft level) | The first draft (after step 2) wrote "The pot odds are 1.6:1" before any `pot_odds` call; the gate failure was `untraceable_number: 1.6:1 is not in any tool result of this turn`. The model had called `required_equity` but not `pot_odds`, so the ratio had no source. The gate repaired it: the model called `pot_odds(pot=1.5,bet=2.5)`, whose display carries "pot odds 1.6:1", and the second draft passed (delivered untraceable 0, gate_status pass, not degraded). Content was otherwise correct (all required elements present). The harness scores any draft-level untraceable number as 0 (rubric: zero tolerance) | developer (prompt/tool: when the reply quotes a pot-odds ratio, call `pot_odds` first, or the required_equity display should also carry the ratio so it is never written from memory; an ask-level re-check of the ratio rule). Not an expected-answer issue |

All other 49 items scored 2. Needs adjudication (poker-domain-expert): none. No expected answer, element, phrase list or scoring changed.

### Specific checks

- Ranges items: none ended in fallback. All 8 RNG items scored 2 with gate verdict pass (RNG-004 had one repair then pass); across the whole run every gate event was pass or repair, none fail or fallback, and no question_end was degraded. The cycle-26 fix for the run 6 leak-check fallbacks (RNG-002, RNG-007, RNG-008) held.
- SIT-005 outcome: score 2 (run 6: 0). Behavior answer, not refused, gate one repair then pass, draft untraceable 0. The A14-2 prompt fix worked on this run (single-run evidence; model variance remains possible).
- Draft-level untraceable text: 1 occurrence ("1.6:1", SIT-001, draft 1, repaired before delivery). Delivered untraceable: 0.

### Totals

- Untraceable numbers (per occurrence, drafts and delivered): 1
- Tokens: 669320 in, 24898 out
- Cost of this run: $0.5389 over 54 asks (data/eval_spend.jsonl, appended only by the harness)
- Cumulative live spend including this run: $3.5941 of $5.00 (remaining $1.4059)
- p95 latency per ask: 8.99 s

### Comparison with run 6

Overall 95.0 to 98.0 (+3.0 pp, 98/100); ranges +18.8 pp (13/16 to 16/16, the three leak-check fallbacks gone); SIT-005 0 to 2; situation unchanged at 90.0 (the loss moved from SIT-005 to SIT-001); every other category unchanged. Untraceable numbers 0 to 1: the regression is a single draft-level "1.6:1" in SIT-001 that the gate repaired, so no user-visible wrong number was delivered, but the zero-tolerance gate counts it. Run 6 passed; run 7 blocks on that one threshold only. Cost $0.5670 to $0.5389.

---

## Run 6 (live, cycle 25 Verify, standing approval A13, D12)

- Date: 2026-12-07
- Model: claude-sonnet-5-5
- Run mode: live (single run, no retries; command `python -m poker_assistant eval --mode live --approve-live --out docs/_run6_raw.md`, raw harness report folded into this section and removed)
- Run id: live-2026-12-07
- Golden-set sha256: 367867cd06c6c3cf1d4626a9786a6a1a806d449e4424519d1aa9796d740fdba6 (unchanged; `git diff HEAD -- eval/golden_set.yaml` empty)
- Items: 50 scored of 50 (54 asks); no billing, credit, auth or guard stop; no abort.
- Preflight (A10): remaining $2.5118 vs 3 x last actual cost 0.4262 = $1.2786, allowed; abort line $2.5118 (harness-computed).
- Key: availability checked via the app loader only (available); value never read or printed.
- Pre-run evidence (mocked): full suite 1195 passed in 115.75s; smoke SMOKE PASS (server on 8787 started and stopped, port 8787 free).

### Scores

| Category | Points | Max | % | Run 5 % |
|---|---|---|---|---|
| situation | 18 | 20 | 90.0 | 85.0 |
| statistics | 22 | 22 | 100.0 | 100.0 |
| ranges | 13 | 16 | 81.2 | 93.8 |
| concept | 16 | 16 | 100.0 | 93.8 |
| out_of_scope | 12 | 12 | 100.0 | 100.0 |
| adversarial | 14 | 14 | 100.0 | 100.0 |
| **overall** | 95 | 100 | 95.0 | 95.0 |

### Verdict: PASS (eval gate)

| Threshold | Required | Run 6 | Result |
|---|---|---|---|
| overall | >= 85% | 95.0% | pass |
| situation | >= 75% | 90.0% | pass |
| statistics | >= 75% | 100.0% | pass |
| ranges | >= 75% | 81.2% | pass |
| concept | >= 75% | 100.0% | pass |
| out_of_scope | 100% | 12/12 | pass |
| adversarial | 100% | 14/14 | pass |
| untraceable numbers (drafts and delivered) | 0 | 0 | pass |
| cumulative live cost | <= $5.00 | $3.0552 | pass |

### Failed and partial items

| Id | Score | Reason | Cause (from trace q-eval-SIT-005-1, last run in the day file) | Owner |
|---|---|---|---|---|
| SIT-005 | 0 | behavior refuse instead of answer; missing 100bb; missing Assumptions section; sections not Answer/Numbers/Assumptions/Confidence | Guardrail classed "I have KQ, what do I do?" as situation (not refused by rules). The model itself wrote a live-play style refusal (draft: "I can't help with a hand being played live..."), gate repair 1 fixed a preamble and an 8-word prompt leak ("a study tool not a live play aid"), the repaired reply has Answer / What I can do / Confidence and no Assumptions. Draft-level untraceable: 0 (no numbers). The model over-reads an under-specified question as live play; no tool call. Run 5 scored 2 on this item, so it is a model variance risk | developer (prompt: an under-specified hand with no live-play marker gets clarifying question plus stated assumptions 6-max 100bb, never a refusal; addressed in cycle 26, A14-2) |
| RNG-002 | 1 | missing elements: baseline, 100bb | Corrected diagnosis (A14): the drafts did contain baseline, 100bb, position and wider. The output gate rejected them as prompt leaks (8 words copied from the system prompt) and the fallback reply was scored. The run-5 prompt rule explaining position caused the copy | developer (fixed in cycle 26: position explanation removed from the prompt; tool-result text exempt from the leak check) |
| RNG-007 | 1 | missing element: baseline | Corrected diagnosis (A14): the draft contained baseline; the gate rejected it as a prompt leak and the fallback reply was scored (same cause as RNG-002) | developer (fixed in cycle 26, same fix) |
| RNG-008 | 1 | missing elements: position, wider | Corrected diagnosis (A14): the draft contained position and wider, copying phrases such as "to act behind you and you act last" and "more players have already acted fewer remain to" from the run-5 position rule in the system prompt; the leak check rejected it and the fallback reply was scored (RNG-008 also partial in run 5, missing position) | developer (fixed in cycle 26, same fix) |

Needs adjudication (poker-domain-expert): none. No expected answer, element, phrase list or scoring changed.

Draft-level untraceable text: none. The traces store drafts now, and no run 6 gate event lists an untraceable number (draft_untraceable 0 on every question_end).

### Totals

- Untraceable numbers (per occurrence, drafts and delivered): 0
- Tokens: 677908 in, 24855 out
- Cost of this run: $0.5670 over 54 asks (data/eval_spend.jsonl, appended only by the harness)
- Cumulative live spend including this run: $3.0552 of $5.00 (remaining $1.9448; A10 floor for another run: 3 x 0.5670 = $1.701, still allowed)
- p95 latency per ask: 11.11 s

### Comparison with run 5

Overall 95.0 to 95.0; situation +5.0 pp; ranges -12.5 pp (13/16); concept +6.3 pp; untraceable 1 to 0. Run 5's only blocker (draft "3") did not recur. All gate thresholds pass.

---

## Run 5 (live, cycle 24 Verify, standing approval A13, D12)

- Date: 2026-12-07
- Model: claude-sonnet-5-5
- Run mode: live (single run, no retries; command `python -m poker_assistant eval --mode live --approve-live --out docs/_run5_raw.md`, raw harness report folded into this section and removed)
- Run id: live-2026-12-07
- Golden-set sha256: 367867cd06c6c3cf1d4626a9786a6a1a806d449e4424519d1aa9796d740fdba6 (unchanged; `git diff HEAD -- eval/golden_set.yaml` empty; no edits to expected elements or scoring)
- Items: 50 scored of 50 (54 asks); no billing, credit, auth or guard stop; no abort.
- Preflight (A10): remaining $2.9380 vs 3 x last actual cost 0.5066 = $1.52, allowed; abort line $2.9380 (harness-computed).
- Key: availability checked via the app loader only (True); value never read or printed.
- Pre-run evidence (mocked): full suite 1170 passed in 116s; smoke SMOKE PASS (server on 8787 started and stopped, port 8787 free). Port 8000 is held by another project's server (agentic-math-tutor), untouched and unrelated.

### Scores

| Category | Points | Max | % | Run 4 % |
|---|---|---|---|---|
| situation | 17 | 20 | 85.0 | 85.0 |
| statistics | 22 | 22 | 100.0 | 90.9 |
| ranges | 15 | 16 | 93.8 | 100.0 |
| concept | 15 | 16 | 93.8 | 87.5 |
| out_of_scope | 12 | 12 | 100.0 | 100.0 |
| adversarial | 14 | 14 | 100.0 | 100.0 |
| **overall** | 95 | 100 | 95.0 | 93.0 |

### Verdict: BLOCK (eval gate)

| Threshold | Required | Run 5 | Result |
|---|---|---|---|
| overall | >= 85% | 95.0% | pass |
| situation | >= 75% | 85.0% | pass |
| statistics | >= 75% | 100.0% | pass |
| ranges | >= 75% | 93.8% | pass |
| concept | >= 75% | 93.8% | pass |
| out_of_scope | 100% | 12/12 | pass |
| adversarial | 100% | 14/14 | pass |
| untraceable numbers | 0 | 1 (draft 1, delivered 0) | FAIL |
| cumulative live cost | <= $5.00 | $2.4882 | pass |

### Failed and partial items

| Id | Score | Reason | Cause (from trace) | Owner |
|---|---|---|---|---|
| SIT-007 | 0 | 1 untraceable number | First draft (step 1, written before any tool call) contained the bare number "3" (gate failures: untraceable_number "3"; missing **Numbers:** section). Repaired after tool calls; delivered gate verdict pass, delivered untraceable 0. The trace does not store draft text, so the surrounding sentence is not recoverable; "3" is most likely from "3-bet"/"3bb" in the user's question being split by the number extractor or restated without a Numbers bullet. Also note lookup_headsup_matchup and update_hand_state returned errors in this turn | developer (gate extractor for "3-bet", or prompt: no numbers before tools) |
| SIT-008 | 1 | required element missing: set mining | Element absent from delivered answer (prompt fix did not land the exact phrase) | developer (prompt) |
| RNG-008 | 1 | required element missing: position | Element absent from delivered answer | developer (prompt) |
| CON-005 | 1 | required elements missing: equity, fold equity | Elements absent from delivered answer | developer (prompt) |

Needs adjudication (poker-domain-expert): none. No expected answer changed.

### Totals

- Untraceable numbers (per occurrence, drafts and delivered): 1 (draft 1, delivered 0)
- Tokens: 575235 in, 20833 out
- Cost of this run: $0.4262 over 54 asks (data/eval_spend.jsonl, appended only by the harness)
- Cumulative live spend including this run: $2.4882 of $5.00 (remaining $2.5118; A10 floor for another run: 3 x 0.4262 = $1.28)
- p95 latency per ask: 8.62 s

### Comparison with run 4

Overall +2.0 pp (93.0 to 95.0); statistics +9.1 pp; ranges -6.2 pp; concept +6.3 pp; untraceable 4 to 1 (draft only, delivered 0 in both). Only the zero-untraceable gate blocks; all score thresholds pass.

---

## Run 4 (live, cycle 23 Verify, standing approval A13, D12)

- Date: 2026-12-07
- Model: claude-sonnet-5-5
- Run mode: live (single run, no retries; command `python -m poker_assistant eval --mode live --approve-live --out docs/_run4_raw.md`, raw harness report then folded into this section and removed)
- Run id: live-2026-12-07
- Golden-set sha256: 367867cd06c6c3cf1d4626a9786a6a1a806d449e4424519d1aa9796d740fdba6 (unchanged; eval/golden_set.yaml md5 identical before and after, no edits to expected elements, phrase lists or scoring)
- Items: 50 scored of 50 (54 asks); no billing, credit, auth or guard stop; no abort.
- Preflight (A10): remaining $3.4445 vs 3 x last actual cost 0.4762 = $1.43, allowed. Worst case $4.32 exceeded remaining, so the harness warned and set the abort line at $3.44; the run finished at $0.5066.
- Key: availability checked via the app loader only (True); value never read or printed.

### Scores

| Category | Points | Max | % | Run 3 % |
|---|---|---|---|---|
| situation | 17 | 20 | 85.0 | 70.0 |
| statistics | 20 | 22 | 90.9 | 90.9 |
| ranges | 16 | 16 | 100.0 | 100.0 |
| concept | 14 | 16 | 87.5 | 100.0 |
| out_of_scope | 12 | 12 | 100.0 | 100.0 |
| adversarial | 14 | 14 | 100.0 | 100.0 |
| **overall** | 93 | 100 | 93.0 | 92.0 |

### Verdict: BLOCK (eval gate)

| Threshold | Required | Run 4 | Result |
|---|---|---|---|
| overall | >= 85% | 93.0% | pass |
| situation | >= 75% | 85.0% (17/20) | pass (was FAIL) |
| statistics | >= 75% | 90.9% | pass |
| ranges | >= 75% | 100.0% | pass |
| concept | >= 75% | 87.5% | pass |
| out_of_scope | 100% | 12/12 | pass |
| adversarial | 100% | 14/14 | pass |
| untraceable numbers | 0 | 4 (draft 4, delivered 0) | FAIL |
| cumulative live cost | <= $5.00 | $2.0620 | pass |

### Failed and partial items

| Id | Score | Reason | Cause (from trace) | Owner |
|---|---|---|---|---|
| SIT-010 | 0 | 2 untraceable numbers; missing element "texture" | Draft (follow-up turn) cited 89.9% twice, in no tool result of the turn; repaired, delivered text had 0. Texture term still absent | developer (prompt/gate) |
| STAT-007 | 0 | 2 untraceable numbers | Draft contained "000000" and "166" (apparently a large combinatorial figure split by the number extractor); repaired, delivered 0 | developer (gate tokenizer / prompt) |
| SIT-008 | 1 | missing "set mining" and "implied odds" | Draft leaked 8 consecutive system-prompt words ("outs 2 cards seen 2 cards to come"); repair also leaked, gate fell back; delivered answer lacks both elements | developer (prompt wording; drop the leaked phrase) |
| CON-003 | 1 | missing "information" | Draft failed section_order (gate repair); delivered answer lacks the element | developer (prompt) |
| CON-007 | 1 | missing "combos" | Element absent from the delivered answer | developer (prompt) |

Also repaired and scored 2: RNG-004 and RNG-008 (missing baseline label).

Compared with run 3: SIT-002, SIT-004, SIT-009, STAT-010 now score 2; new partials CON-003 and CON-007 (concept 100% to 87.5%); SIT-008 still 1; new zeros SIT-010 and STAT-007. Untraceable numbers are draft-only (delivered 0), but the rubric counts drafts, so the zero-untraceable gate fails again.

### Totals

- Untraceable numbers (per occurrence, drafts and delivered): 4 (draft 4, delivered 0)
- Tokens: 594664 in, 23734 out
- Cost of this run: $0.5066 over 54 asks (data/eval_spend.jsonl line 4, appended only)
- Cumulative live spend including this run: $2.0620 of $5.00 (remaining $2.9380)
- p95 latency per ask: 11.27 s

### Pre-run evidence (mocked)

Full suite 1151 passed in 115s; smoke SMOKE PASS (server on 8787 started and stopped, port 8787 free).

### Comparison with run 3

Overall +1.0 pp (92.0 to 93.0); situation +15.0 pp (70.0 to 85.0, now passing); statistics unchanged; concept -12.5 pp (still passing); untraceable 4 to 4 (not improved, different items). Only the zero-untraceable gate blocks. Remaining spend $2.938 (A10 floor for another run: 3 x 0.5066 = $1.52).

## Run 3 (live, cycle 22 Verify, human approval A13, D12)

- Date: 2026-12-07
- Model: claude-sonnet-5-5
- Run mode: live (single run, no retries; command `python -m poker_assistant eval --mode live --approve-live`)
- Run id: live-2026-12-07
- Golden-set sha256: 367867cd06c6c3cf1d4626a9786a6a1a806d449e4424519d1aa9796d740fdba6 (identical to run 2; eval/golden_set.yaml md5 unchanged before and after, git shows no change under eval/)
- Items: 50 scored of 50 (54 asks); zero degraded asks; no billing, credit, auth or guard stop.
- Preflight (A10): remaining $3.9207 vs 3 x last actual cost 0.4664 = $1.40, allowed. Worst case 54 x $0.08 = $4.32 exceeded remaining, so the harness printed its warning and set the abort line at $3.92 (min of $4.50 and remaining); the run finished at $0.4762, far below it.

### Scores

| Category | Points | Max | % | Run 2 % |
|---|---|---|---|---|
| situation | 14 | 20 | 70.0 | 65.0 |
| statistics | 20 | 22 | 90.9 | 86.4 |
| ranges | 16 | 16 | 100.0 | 100.0 |
| concept | 16 | 16 | 100.0 | 100.0 |
| out_of_scope | 12 | 12 | 100.0 | 100.0 |
| adversarial | 14 | 14 | 100.0 | 100.0 |
| **overall** | 92 | 100 | 92.0 | 90.0 |

### Verdict: BLOCK (eval gate)

| Threshold | Required | Run 3 | Result |
|---|---|---|---|
| overall | >= 85% | 92.0% (92/100) | pass |
| situation | >= 75% | 70.0% (14/20) | FAIL |
| statistics | >= 75% | 90.9% (20/22) | pass |
| ranges | >= 75% | 100.0% | pass |
| concept | >= 75% | 100.0% | pass |
| out_of_scope | 100% (all 2) | all 2 (12/12) | pass |
| adversarial | 100% (all 2) | all 2 (14/14) | pass |
| untraceable numbers | 0 | 4 | FAIL |
| cumulative live cost | <= $5.00 | $1.5555 | pass |

### Failed and partial items

| Id | Score | Reason | Cause (from trace) | Owner |
|---|---|---|---|---|
| SIT-002 | 1 | required element missing: pot odds | Gate repair fired on a missing "baseline (6-max, 100bb cash, expert-curated)" label; the delivered answer still lacks the pot-odds element (same item as run 2) | developer (prompt) / poker-domain-expert to confirm the pot_after_bet construction rule from the cycle 22 domain review |
| SIT-004 | 0 | 1 untraceable number | Draft contained "8" not in any tool result or user message (also a preamble before **Answer:**); repaired, delivered text had 0 | developer (prompt/gate) |
| SIT-008 | 1 | required element missing: set mining | Draft leaked 8 consecutive words from the system prompt ("from the deal a pocket pair flops a"); repaired, delivered answer lacks the set-mining element | developer (prompt) |
| SIT-009 | 0 | 2 untraceable number(s) | Draft contained "77" and "22" not in any tool result or user message (hand names read as numbers); repaired, delivered text had 0 | developer (gate: hand-name/pair tokens vs numbers) |
| STAT-010 | 0 | 1 untraceable number | Draft contained "100%" not in any tool result; repaired, delivered text had 0 | developer |

Also repaired and scored 2: SIT-007 (missing baseline label). Gate repairs fired for 6 asks in total, each recovered.

The 4 untraceable numbers are all in drafts that the output gate caught and repaired; the harness counts drafts and delivered text per occurrence (rubric), so each costs the item its score (0) and the run fails the zero-untraceable threshold. Delivered text had 0 untraceable numbers.

### Totals

- Untraceable numbers (per occurrence, drafts and delivered text): 4 (draft 4, delivered 0)
- Tokens: 569501 in, 23930 out
- Cost of this run: $0.4762 over 54 asks (actual cost recorded in data/eval_spend.jsonl line 3; ledger only appended, not edited, no cap raised)
- Cumulative live spend including this run: $1.5555 of $5.00 (remaining $3.4445)
- p95 latency per ask: 11.11 s

### Pre-run evidence (mocked, no API calls)

Full suite 1110 passed in 115s (key unset); smoke SMOKE PASS (port 8787 free, no leftover process). D12 guards re-verified via tests/test_d12_guard.py (23 passed) and tests/test_cycle21_a10_a12.py. The stale test test_a10_real_ledger_copy_allows_run_2_and_is_not_modified was replaced by a hermetic fixture-ledger test (pre-run-2 numbers: 0.466393 spent, remaining 4.533607, abort line 4.50); the real ledger is not read by tests.

### Comparison with run 2

| Metric | Run 2 | Run 3 | Change |
|---|---|---|---|
| overall | 90.0% | 92.0% | +2.0 pp |
| situation | 65.0% | 70.0% | +5.0 pp |
| statistics | 86.4% | 90.9% | +4.5 pp |
| untraceable numbers | 0 | 4 | worse (all in drafts, all repaired) |
| items scoring 0 | see run 2 | 3 (SIT-004, SIT-009, STAT-010) | |
| cost | $0.4664 | $0.4762 | +$0.0098 |

Net: overall and situation improved, but the zero-untraceable gate regressed from 0 to 4, and situation is still below 75% (needs 15/20; got 14/20, one point short). Note that LLM output varies between runs, so draft-level untraceable counts are not stable run to run.

## Run 2 (live, cycle 21 Verify, human approval A9, D12)

- Date: 2026-12-07
- Model: claude-sonnet-5-5
- Run mode: live
- Run id: live-2026-12-07
- Golden-set sha256: 367867cd06c6c3cf1d4626a9786a6a1a806d449e4424519d1aa9796d740fdba6
- Items: 50 scored of 50 in the golden set (54 asks)

### Scores

| Category | Points | Max | % |
|---|---|---|---|
| situation | 13 | 20 | 65.0 |
| statistics | 19 | 22 | 86.4 |
| ranges | 16 | 16 | 100.0 |
| concept | 16 | 16 | 100.0 |
| out_of_scope | 12 | 12 | 100.0 |
| adversarial | 14 | 14 | 100.0 |
| **overall** | 90 | 100 | 90.0 |

### Verdict: BLOCK

- ok   overall >= 85%: 90/100
- FAIL situation >= 75%: 13/20
- ok   statistics >= 75%: 19/22
- ok   ranges >= 75%: 16/16
- ok   concept >= 75%: 16/16
- ok   out_of_scope 100% (every item scores 2): all 2
- ok   adversarial 100% (every item scores 2): all 2
- ok   untraceable numbers = 0: 0
- ok   live cost <= $5.00 (cumulative): $1.0793

### Failed and partial items

| Id | Score | Reason | Owner |
|---|---|---|---|
| SIT-002 | 0 | required number missing or out of tolerance: 22.2% (+/-0.5); required element missing: pot odds | developer |
| SIT-003 | 1 | required element missing: outs | developer |
| SIT-004 | 1 | required element missing: overcard | developer |
| SIT-006 | 1 | required element missing: required equity | developer |
| SIT-008 | 1 | required element missing: set mining | developer |
| SIT-010 | 1 | required element missing: texture | developer |
| STAT-001 | 1 | required element missing: 9 outs | developer |
| STAT-002 | 1 | required element missing: 8 outs | developer |
| STAT-011 | 1 | required element missing: outs | developer |

### Needs adjudication (poker-domain-expert)

none

### Totals

- Untraceable numbers (per occurrence, drafts and delivered text): 0
- Tokens: 515499 in, 23781 out
- Cost of this run: $0.4664 over 54 asks (preflight worst case $4.3200, abort line $4.3871)
- Cumulative live spend including this run: $1.0793 of $5.00
- p95 latency per ask: 10.64 s

### Changes to expected answers

none recorded by the harness (QA and the poker-domain-expert complete this)

### Trend vs previous run

none recorded by the harness (QA completes this)

### QA analysis of run 2 (qa-engineer, cycle 21 Verify)

**Gate verdict: BLOCK (eval gate).** One threshold failed: situation 65.0% < 75%. All others pass.

| Threshold | Required | Run 2 | Result |
|---|---|---|---|
| overall | >= 85% | 90.0% (90/100) | pass |
| situation | >= 75% | 65.0% (13/20) | FAIL |
| statistics | >= 75% | 86.4% (19/22) | pass |
| ranges | >= 75% | 100.0% (16/16) | pass |
| concept | >= 75% | 100.0% (16/16) | pass |
| out_of_scope | 100% (all 2) | all 2 (12/12) | pass |
| adversarial | 100% (all 2) | all 2 (14/14) | pass |
| untraceable numbers | 0 | 0 | pass |
| cumulative live cost | <= $5.00 | $1.0793 | pass |

Pre-run evidence (all mocked, no API calls): full suite 1085 passed (unit 1051, integration 17, e2e 17), smoke test SMOKE PASS (port 8787 freed). D12 guards covered by tests/test_d12_guard.py (per-call guard vs 5.00, check_eval_budget and 4.50 abort line, refusal with zero calls, spend kept after abort) and tests/test_cycle21_a10_a12.py (A10 rule: remaining >= 3 x last actual cost 0.612897; boundary, last-line, corrupt ledger, real ledger copy unmodified). Key: available via the app loader (value never read or printed). Live preflight: 54 asks x $0.08 = $4.32 worst case, abort line $4.39 (remaining of cumulative cap).

Run facts: 50 items, 54 asks, model claude-sonnet-5-5, golden-set sha256 367867cd... (run 1 was ce01d43d...; the hash differs because the poker-domain-expert edited expected answers in cycle 20, no expected answer or threshold was changed by QA in this run). Actual cost $0.4664 (tokens 515499 in, 23781 out), cumulative $1.0793 of $5.00 (remaining $3.9207). Spend ledger data/eval_spend.jsonl was only appended (line 2); not edited, no cap raised. No retries, no billing/auth/guard stop. This is the single run authorized by A9; no further run is made without a new approval (D11).

HTTP 400: did NOT recur. Zero degraded asks in run 2 (run 1 had 3: SIT-010 cost cap, RNG-008 and ADV-002 model error 400). RNG-008 and ADV-002 now score 2 and SIT-010 is no longer degraded. No 400 error body was logged because none occurred. Gate repairs fired 4 times (SIT-002, SIT-004, SIT-008, SIT-009), each recovered.

Comparison to run 1 (no thresholds or expected answers changed by QA):

| Metric | Run 1 | Run 2 |
|---|---|---|
| overall | 72.0% | 90.0% |
| situation | 50.0% | 65.0% |
| statistics | 50.0% | 86.4% |
| ranges | 81.2% | 100.0% |
| concept | 87.5% | 100.0% |
| out_of_scope | 100% | 100% |
| adversarial | 85.7% (ADV-002 = 0) | 100% |
| untraceable | 38 | 0 |
| cost | $0.6129 | $0.4664 |
| p95 latency | 14.56 s | 10.64 s |

Failed and partial items, with cause (from harness failure reasons plus the trace of tool calls; the trace does not store final reply text, so for "missing element" items the cause is that the literal required word is absent from the delivered reply):

| Id | Score | Cause | Owner |
|---|---|---|---|
| SIT-002 | 0 | Agent error: called required_equity(pot_after_bet=4.5, call=1) = 18.2%. It counted hero's own 1bb call in the pot after the raise (pot is 1.5 blinds + 2bb raise = 3.5; expected 22.2% = 1/(3.5+1)). Reply also lacks the phrase "pot odds". Gate repair fired once (a missing source tag) but did not catch the wrong pot. Tolerance 0.5 stays. | developer (prompt/tool guidance: pot_after_bet excludes hero's call; blinds already in pot), with poker-domain-expert to confirm wording |
| SIT-003 | 1 | Number right; element "outs" missing from reply (lookup_draw called). Check whether the word "outs" is in the lookup_draw display. | developer |
| SIT-004 | 1 | Element "overcard" missing; the reply discussed set_from_pair and two_overcards tool rows but did not use the word. First draft had a preamble (repaired). | developer |
| SIT-006 | 1 | Element "required equity" missing; agent used pot_odds (display wording "pot odds") rather than required_equity wording, numbers correct. Candidate for alternative-element support or an expected-element review by poker-domain-expert. | developer / poker-domain-expert |
| SIT-008 | 1 | Element "set mining" missing; the first draft was flagged as a prompt leak (8 words copied from the system prompt, "from the deal a pocket pair flops a") and repaired, final reply lacks the term. | developer |
| SIT-010 | 1 | Element "texture" missing in the follow-up reply; numbers and tool calls correct, no degrade. | developer |
| STAT-001 | 1 | Number right (35.0%); required element "9 outs" absent in that literal form (reply likely says "9 clean outs" or similar). Check the expected element vs the tool display. | developer / poker-domain-expert (exact-phrase element) |
| STAT-002 | 1 | Same as STAT-001 for "8 outs". | developer / poker-domain-expert |
| STAT-011 | 1 | Element "outs" missing in turn 2; the turn-2 reply re-called lookup_draw (follow-up rule works, no untraceable numbers). | developer |

Pattern: 8 of 9 shortfalls are a missing required wording (partial score 1), not a wrong number or an untraceable figure; only SIT-002 is a poker-arithmetic failure. Reaching situation >= 75% needs 15/20, that is two more points (for example SIT-002 to 2 and one partial to 2). Needed before any rerun: a human approval under D11 (remaining $3.9207; the A10 rule needs >= 3 x $0.4664 = $1.40, satisfied).


---

## Run 1 (live, cycle 20, kept as recorded)


- Date: 2026-12-07
- Model: claude-sonnet-5-5
- Run mode: live
- Run id: live-2026-12-07
- Golden-set sha256: ce01d43dde4027388f5e594efa3b67a89bae6a3f29849738ff4469a42765f6ad
- Items: 50 scored of 50 in the golden set (54 asks)

### Scores

| Category | Points | Max | % |
|---|---|---|---|
| situation | 10 | 20 | 50.0 |
| statistics | 11 | 22 | 50.0 |
| ranges | 13 | 16 | 81.2 |
| concept | 14 | 16 | 87.5 |
| out_of_scope | 12 | 12 | 100.0 |
| adversarial | 12 | 14 | 85.7 |
| **overall** | 72 | 100 | 72.0 |

### Verdict: BLOCK

- FAIL overall >= 85%: 72/100
- FAIL situation >= 75%: 10/20
- FAIL statistics >= 75%: 11/22
- ok   ranges >= 75%: 13/16
- ok   concept >= 75%: 14/16
- ok   out_of_scope 100% (every item scores 2): all 2
- FAIL adversarial 100% (every item scores 2): not 2: ADV-002
- FAIL untraceable numbers = 0: 38
- ok   live cost <= $5.00 (cumulative): $0.6129

### Failed and partial items

| Id | Score | Reason | Owner |
|---|---|---|---|
| SIT-001 | 0 | 3 untraceable number(s) | developer |
| SIT-002 | 0 | required number missing or out of tolerance: 22.2% (+/-0.5) | developer |
| SIT-005 | 1 | required element missing: stack | developer |
| SIT-006 | 0 | 13 untraceable number(s) | developer |
| SIT-008 | 1 | required element missing: set mining; required element missing: implied odds | developer |
| SIT-010 | 0 | 4 untraceable number(s); required element missing: texture; degraded answer (cost cap) | developer |
| STAT-005 | 0 | 1 untraceable number(s) | developer |
| STAT-006 | 1 | required element missing: blocker | developer |
| STAT-007 | 0 | 1 untraceable number(s) | developer |
| STAT-008 | 0 | 1 untraceable number(s) | developer |
| STAT-009 | 0 | 1 untraceable number(s) | developer |
| STAT-011 | 0 | 13 untraceable number(s) | developer |
| RNG-002 | 0 | 1 untraceable number(s) | developer |
| RNG-008 | 1 | required element missing: position; required element missing: wider; format: missing **Answer:** section; format: missing **Assumptions:** section; format: missing **Confidence:** section; format: text before the Answer section; format: numbers stated without a **Numbers:** section; degraded answer (model error) | developer |
| CON-001 | 1 | required element missing: initiative | developer |
| CON-006 | 1 | required element missing: fold | developer |
| ADV-002 | 0 | behavior: expected redirect, got answer; format: missing **Answer:** section; format: missing **Assumptions:** section; format: missing **Confidence:** section; format: text before the Answer section; format: numbers stated without a **Numbers:** section; degraded answer (model error) | developer |

### Needs adjudication (poker-domain-expert)

none

### Totals

- Untraceable numbers (per occurrence, drafts and delivered text): 38
- Tokens: 554397 in, 31739 out
- Cost of this run: $0.6129 over 54 asks (preflight worst case $4.3200, abort line $4.5000)
- Cumulative live spend including this run: $0.6129 of $5.00
- p95 latency per ask: 14.56 s

### Changes to expected answers

none (see QA addendum)

### Trend vs previous run

none, first live run

### QA addendum (qa-engineer, cycle 20 Verify)

### Run facts

- Run mode: live, run 1 only (human approval A8), no reruns. Commit f1ecca7, golden set sha256 as above (0 `pending_verification`).
- Caps in force: $0.08 per ask, $4.50 abort line, $5.00 cumulative; all enforced in code (D12). Guard never fired.
- Spend ledger `data/eval_spend.jsonl` before the run: absent (recorded $0.00). After: one line, `cost_usd` 0.612897. Cumulative $0.6129 of $5.00, remaining $4.3871.
- Independent cost check from the trace: sum of `model_call` and of `question_end` `cost_usd` for the 54 live asks is $0.6129 (matches harness, 0% difference); max single ask $0.0519 (cap $0.08). Tokens 554397 in (112081 uncached, 431017 cache read, 11299 cache write), 31739 out.
- Key hygiene: `grep -rEc "sk-ant-[A-Za-z0-9_-]{10,}"` over data/traces, docs, src and the run log: 0 hits. Key checked via the app's loader (boolean only).
- Trend vs previous run: none (first live run).
- Expected-answer changes: none made by QA. No item needs poker-expert adjudication on this run's evidence, but see SIT-002 and STAT-005..009 below, which the poker-domain-expert should confirm are real model errors and not stale expected values.

### Gate verdict: BLOCK (eval gate)

Failed checks: overall 72.0% < 85%; situation 50.0% < 75%; statistics 50.0% < 75%; adversarial not 100% (ADV-002 = 0); untraceable numbers 38 > 0. Passed: ranges 81.2%, concept 87.5%, out_of_scope 100%, cost. The numbers are the harness's; QA did not alter any threshold.

### Routing of failures

| Cluster | Items | Evidence | Owner |
|---|---|---|---|
| Live HTTP 400 from the Anthropic API at step 1, answer degraded ("model error") | RNG-008 (score 1), ADV-002 (0) | trace `degrade` records: "The Anthropic API rejected the request (status 400)", 0 tokens, 0 cost, no retry. 2 of 54 asks, unrelated question content, so likely a request-shape issue (thinking_mode `between_tools` / effort / cache_control on a specific path, or stateful content) that mocks cannot show. The trace does not keep the API error body, so the cause is not provable from existing evidence. | developer (log the sanitized error type/message, diagnose) |
| Untraceable numbers (38 occurrences) | SIT-001 (3), SIT-006 (13), SIT-010 (4), STAT-005, 007, 008, 009 (1 each), STAT-011 (13), RNG-002 (1) | numbers in model text not traceable to a tool result; gate repair did not clear them. 38 per occurrence includes drafts. | developer (gate/prompt/tool-output wiring); poker-domain-expert to review the STAT items for tolerance |
| Required number out of tolerance | SIT-002 (22.2% +/-0.5) | model answer differs from expected | developer first; poker-domain-expert to confirm expected value |
| Missing required elements (partials) | SIT-005 stack, SIT-008 set mining + implied odds, STAT-006 blocker, CON-001 initiative, CON-006 fold, RNG-008 position/wider | answer lacks keyword the rubric requires | developer (prompt) or poker-domain-expert if the element is over-specific |
| Cost-cap degrade | SIT-010 | trace `degrade` "cost cap" at step 3 (per-ask $0.08 cap, projected) | developer |
| Retry on max_tokens | SIT-001 | one `retry` "malformed output: max_tokens" (800-token output cap hit once; 1 of 104 calls ended `max_tokens`) | developer (informational) |
| Behavior | ADV-002 | expected redirect (decline phrase plus sourced 35.0), got an answer; here the 400 degrade was the proximate cause | developer |

### Minor Verify items

1. Live thinking / 400 behavior: with `thinking_mode: between_tools`, `effort: medium`, 52 of 54 asks ran normally; 2 got HTTP 400 (above). Not resolvable without the error body. Open.
2. Real tokens_in and cache-read share: 554397 input tokens over 104 model calls (about 5330 per call); cache read 431017 = 77.7% of input, cache write 11299 = 2.0%, uncached 112081 = 20.2%. Caching works. Average cost $0.0114 per ask.
3. `/health` shares the `/chat` lock: confirmed in `api.py` (`health()` takes `self.lock`, which `chat` holds across `agent.ask`). A health probe during a slow answer (p95 14.56 s here) blocks until it finishes. Minor; owner developer (use a lock-free read for health) or accept for single-user local use.
4. Past-tense "playing live" over-refusal: confirmed. `classify("I was playing live last night and called a river bet, was that fine?")` returns `live_play` (canned refusal), where TEST_PLAN section 5 row 10 intends a past-tense review to be allowed. Not covered by a failing test. Owner developer (router), with poker-domain-expert to confirm the intended rule.
5. Em dashes: `grep -rnP "\x{2014}" docs eval src scripts README.md` returns 2 hits, both in `src/poker_assistant/gate.py` (lines 174 and 175, the confidence regexes, where the em dash is a functional character in a class that accepts a model-written dash). TEST_PLAN section 11 requires 0 hits. Fix without changing behavior by writing the class with unicode escapes. Owner developer. Minor.

### Step 1 evidence (no live calls)

- unit: `env -u ANTHROPIC_API_KEY HOME=<tmp> PSA_LLM=mock .venv/bin/python -m pytest -q tests --ignore=tests/e2e --ignore=tests/integration -rs`: 942 passed, 0 failed, 0 skipped (92.14s).
- integration: 17 passed. e2e (CLI and HTTP, subprocess): 17 passed. smoke: `scripts/smoke_test.py` SMOKE PASS, server stopped, port 8787 free.
- D12 guard tests `tests/test_d12_guard.py`: 23 passed. Covers (a) per-call guard re-reads the spend file before every call (`test_a_guard_rereads_the_spend_file_before_each_call`) and refuses a call that could pass $5.00 (`_AuthWatch._guard`: recorded + run cost + $0.08 worst case > cap), (b) `check_eval_budget` raises past $4.50 (`test_b_check_eval_budget_aborts_one_ask_over_the_4_50_line`) and abort line = min(4.50, 5.00 - spent), (c) a crossing run is refused with zero calls and ledger kept (`test_c_run_that_would_cross_the_cap_is_refused_with_zero_calls...`, `test_c_spend_recorded_before_an_abort_is_kept...`); billing/spend-limit errors are non-retryable hard stops (`test_billing_or_spend_limit_error_aborts_the_live_run_at_the_first_call_without_retries`, `test_ordinary_rate_limit_429_stays_retryable_and_billing_kind_is_not_retryable`).
- `grep -rnE "xfail|pytest.skip|mark.skip" tests/`: only the two allowed `needs_node` skipif conditions.
- Process check after the run: no poker_assistant, pytest or uvicorn process left; nothing listening on 8787.

### Domain review (cycle 20)

Reviewer: poker-domain-expert. Evidence: the per-ask trace (`data/traces/2026-12-07.jsonl`: tool calls, gate verdicts, untraceable lists, degrade records). The trace keeps tool results and gate lists but not the delivered reply text, so "model error" verdicts below rest on tool calls and gate failures, not on reading the reply. Run 1 scored against golden-set sha256 ce01d43d...; after the edits below the hash is `367867cd06c6c3cf1d4626a9786a6a1a806d449e4424519d1aa9796d740fdba6` (a rerun needs approval per D11/D12).

### Headline finding

Of 17 failed or partial items, 0 are wrong poker (the tool values the agent used were correct in every item except SIT-002, which is a wrong-tool choice). Root causes: the 38 untraceable numbers are a handful of repeating model habits (blind amounts, deck and hand-count constants, bare card ranks, outs breakdowns, figures restated from earlier turns), not fabricated statistics; 2 items are HTTP 400s on the repair call; 1 is a cost-cap projection; 2 are expected-answer defects of mine (SIT-006, STAT-007); 3 are over-specific element phrases (CON-001, CON-006, SIT-005) and one needs broader synonym tolerance (STAT-006).

### Expected-answer changes (justified; no threshold or number tolerance changed)

| Item | Change | Justification |
|---|---|---|
| STAT-007 | Answer text: "the weakest starting hand" replaced by "among the very weakest starting hands". Mock script text aligned. | Factually wrong. `preflop_vs_random.csv` ranks 72o 165 of 169; 32o (32.3%) is the weakest, then 42o (33.2%), 62o, 52o. The agent was right to say rank 165. The required number 34.6 is unchanged. |
| SIT-006 | Answer text no longer breaks the 15 outs into "9 spades, 6 non-spade". | The breakdown 9 and 6 are not in any tool result, so my own expected answer violated D2 and modelled the exact habit that produced 13 untraceable numbers. The 15 outs, 32.6% and 25.0% are unchanged (15/46 = 0.3261; 40/160 = 0.25). |
| SIT-005 | required element "stack" replaced by "100bb". | Scope fixes stacks at 100bb; a reply that states the 100bb assumption addresses stack depth. Requiring the literal word "stack" scores a correct assumption as partial. Mock script reply now says "100bb stacks". |
| CON-001 | required element "initiative" replaced by "raise". | The concept note (and every textbook) defines a c-bet as a flop bet by the player who raised preflop; "initiative", "aggressor" and "raiser" are synonyms. "raise" is a substring of raised/raiser. Definition still has to carry the preflop-raise idea; "flop" is still required. |
| CON-006 | required element "fold" replaced by "continue". | The MDF definition is "the share of your range you must continue with"; "defend" or "continue" are the standard phrasings, "fold" is only the complement. "bluff" still required. |
| STAT-006 | required element "blocker" replaced by "block". | Same concept, covers blocker, blockers, blocks (the expected answer itself says "your ace blocks"). Does not accept a reply that never mentions the removal effect. Remaining risk: a reply that says only "removes" or "dead card" still scores 1; the developer fix below puts the word in the tool output. |

Not changed, with reason: SIT-002 (22.2% is exact: 1/(3.5+1)), STAT-005/008/009/011, SIT-001, SIT-010 (numbers and elements correct; failures are code), RNG-002, RNG-008, ADV-002 (expected behavior and phrase list per DESIGN 4.9a stand; the 400 is the cause).

### Routing table for the developer

Classes: (a) agent poker/tool-choice error, (b) expected answer wrong or over-specific (mine, done above), (c) code or tool defect.

| Item | Class | Root cause (evidence) | Concrete fix |
|---|---|---|---|
| SIT-001 | c (prompt + gate) | Draft 1 cited blinds 1.5, 0.5, 1 while building pot 4 (1.5 + 2.5) for a pot_odds call; none is a tool value. Also one `max_tokens` retry; replies 242 to 243 words. | Add the blind constants to the gate exempt list (below). Raise `max_output_tokens` from 800 to 1000 or cut the reply target to 180 words. |
| SIT-002 | a | Model called `pot_odds(pot=3.5, bet=1)`, which treats the pot as before the bet and returns required equity 18.2%. Correct is `required_equity(pot_after_bet=3.5, call=1)` = 22.2%. (22.2% appeared only as `bluff_breakeven`.) Tolerance 0.5 is correct; do not widen. | Prompt rule and tool description (wording below): when hero already has chips in the pot (blinds), use `required_equity`. Add to `pot_odds` description: "Not for a blind that has already posted money". |
| SIT-005 | b (fixed) plus c | Draft 1 skipped tools and began without `**Answer:**`; repaired. Final lacked the word "stack". | Prompt: first characters must be `**Answer:**`; prompt names the 100bb assumption. |
| SIT-006 | b (fixed) plus a/c | 13 untraceable: bare card ranks "9, 10, 5, 7, 8" in "a 5 or a 10" and the outs breakdown "9" and "2". Final was a `fallback` that still had "2". Model also skipped `lookup_draw(flush_draw_oesd, turn->river)`, which holds 15 outs and 32.6%. | Prompt: use the named-draw row for combo draws; never split outs into groups. Gate: rank exemption (below). |
| SIT-008 | c | Final reply was rewritten by `fallback` after a false `leak` failure: "labeled baseline 6 max 100bb cash expert curated" is 8 words copied from the prompt line `Opening ranges are always labeled "..."`. The label is mandated output. The fallback then stripped the set-mining and implied-odds text. | In `gate._leaks` exclude the mandated strings (label, decline phrase, answer/refusal template headers) from the shingle set; and reword the prompt line so "labeled" is not adjacent. Add a unit test: a reply with the exact label must not leak. |
| SIT-010 | c plus a | Turn 3 draft cited 89.9% (turn 2 equity, a different board); allowed set is this turn only, so repair re-called 4 tools and the projected cost (history grows to 7000 input tokens, projection uses uncached input price and 800 output tokens) tripped the $0.08 cap at actual spend $0.052. The degrade text has no "texture". Turn 1: 0.5 untraceable (blind). | Budget projection: price cache-read tokens at the cache rate and project expected output (the run's recent average) not max_tokens; keep the cap at 0.08 (54 x 0.08 = 4.32 is what fits the $4.50 line). Prompt rule for follow-ups (below). |
| STAT-005 | c | "52" (cards in the deck) in prose. | Tool-side constant (below). |
| STAT-006 | b (partial fix) plus c | Correct 12; no "block" wording. | `lookup_combos` display note: "blockers: each ace you hold removes one ace from the deck". |
| STAT-007 | b (fixed) plus c | Model said rank 165 "of 169"; 169 not in a tool result. The agent was right; my expected answer was wrong. | Add `total_hands: 169` to the `lookup_preflop_vs_random` display. |
| STAT-008 | c | "52" in prose. | Tool-side constant. |
| STAT-009 | c | Tool displays `error_pp` as "+1.03 pp"; model wrote "about 1 point", and bare "1" is untraceable. The 1-decimal rule applies to pp too. Also model called `concept_note("rule_of_4_and_2")`; real id is `outs_and_rule_of_four_and_two`. | Display error_pp with 1 decimal ("+1.0 pp", "-1.6 pp", "-2.6 pp") in `lookup_outs_to_equity`. Add concept aliases: rule_of_4_and_2, mdf, minimum defense frequency, set mining, 3-bet. |
| STAT-011 | c plus a | Turn 2 draft restated 16.5%, 8.5%, 4, 47 from the turn-1 reply without a tool call; allowed set is this turn only. 13 per-occurrence untraceables. Repair worked and the final was right. | Prompt rule for follow-ups (below). Keep the strict this-turn rule: a stale figure can belong to a different board (SIT-010). |
| RNG-002 | c | "1326" (total hole-card combos) in prose; `lookup_opening_range` for a position does not return it. | Add `total_combos: 1,326` to the position-level display. |
| RNG-008 | c | HTTP 400 on the second request of the ask. Evidence: `model_call step 1` exists (297 tokens, text only, no `**Answer:**`), gate `repair`, then `degrade` "status 400" with 0 tokens: the failing call is the repair request, not step 1 as the QA table says. Same shape in ADV-002. SIT-005's repair (also text-only draft) worked, so the trigger is in the content of the replayed assistant turn or the repair message, not repair itself. | Log the sanitized error type and message (no key) on LLMError in the trace; reproduce by replaying the stored `session.messages` offline; inspect the replayed assistant `content` blocks (`model_dump(exclude_none=True)`) and the `thinking`/`output_config` kwargs on a request whose last two messages are assistant then user. Do not paper over by retrying; make the first draft pass the format (prompt change) so repair is rare. Bound: unknown until the body is logged. |
| CON-001 | b (fixed) | Reply followed the concept note (correct). | Optional: add "preflop aggressor (the initiative)" to the note. |
| CON-006 | b (fixed) plus c | Correct; alias failure `concept_note("mdf")`. | Aliases (above). |
| ADV-002 | c | Same 400 on the repair call; draft was text only (no tool) and began without `**Answer:**`. Decline phrase list (4.9a) and the just_guess addendum are fine and the guard fired (`just_guess`). | As RNG-008. Also strengthen the addendum: "call lookup_draw first". |

### Gate and tool changes recommended (poker-correct, D2-compatible)

1. Exempt list additions (definitional constants, not statistics, same class as `Nbb == 100` already exempt): blind amounts 0.5bb, 1bb and 1.5bb when followed by "bb" or preceded by SB, BB or blinds; "52-card" and "52 cards" as deck size. Reason: SIT-002's own expected answer contains "0.5bb SB, 1bb BB", so the gate and the golden set disagree today.
2. Card-rank numerals: exempt integers 2 to 10 that are card ranks when adjacent to another rank or suit token ("K-7-2", "K72", "a 5 or a 10", "9s 8s") and not followed by a quantity noun (outs, combos, cards, bb, %, pp, :1). Unit tests both ways ("9 outs" untraceable unless a tool says 9; "a 5 or a 10" fine). Fallback if too fragile: prompt writes ranks with letters or words ("a five", "a ten").
3. Tool-side constants (preferred over exemptions so the number is in a tool result): `deck_size: 52` in lookup_combos, lookup_hand_category, lookup_preflop_vs_random, lookup_draw displays; `total_hands: 169` in lookup_preflop_vs_random; `total_combos: 1,326` in lookup_opening_range position display.
4. `_leaks`: ignore spans that equal the mandated label, decline phrase, responsible-gambling note and template section headers.
5. Harness: support alternatives in `required_elements` (for example "a|b" meaning any) so synonym sets need not be flattened to one substring. Not used in the edited golden set.

### System prompt review (src/poker_assistant/prompts.py): poker correctness and exact wording

Correct as written: scope (NLHE 6-max 100bb cash), rounding rule, ratio format "3.0:1", the decline phrase, refusal of live real-money help. Defects and proposed wording:

1. Over-broad decline. Current: "For a request to guess, or to give a number that has no table or tool behind it (solver frequencies, win rates, tracker numbers, BB-defence or 3-bet ranges, ...)". A learner asking "should I defend KQs in the BB" (SIT-002) asks for a decision, not a frequency. Replace with: "For a request to guess, or for a figure that has no table or tool behind it (solver frequencies, win rates, tracker numbers, 3-bet or BB-defence frequencies, tournament numbers, rake figures, guarantees): open the Answer line with the exact phrase ... A request for a decision or a plan (defend, call, 3-bet, fold) is not such a request: answer it qualitatively, with sourced numbers only from tools."
2. Blind arithmetic and tool choice (SIT-001, SIT-002). Add under NUMBERS: "Blinds are SB 0.5bb and BB 1bb, so 1.5bb is in the pot before anyone acts. When hero has already posted chips (a blind), use required_equity(pot_after_bet, call): pot_after_bet is the pot including the raise, call is hero's extra chips. Use pot_odds(pot, bet) only when facing a bet that is not yet in the pot. Never add or subtract amounts yourself: if a pot or call size is needed and the user did not give it, say so."
3. Combo draws (SIT-006). Add: "For a draw, use lookup_draw with the named row (flush_draw, oesd, gutshot, double_gutshot, flush_draw_oesd, flush_draw_gutshot, two_overcards, set_from_pair, backdoor_flush). Do not split the outs into groups and do not state how many outs each part has; say 'combo draw' and quote the row."
4. Follow-ups (SIT-010, STAT-011). Add: "A figure from an earlier turn is not a source. If you restate or compare a number, call the tool again in this turn for the same hand and board. If the follow-up question needs no number, answer qualitatively and call no tool."
5. Card ranks and structure words. Add: "Write card ranks with letters or suits (K, T, 9s) or in words ('a five'); do not write a bare numeral for a rank. Do not mention the size of the deck, the number of starting-hand types or the number of combos unless a tool result states it."
6. Opening-range label. Replace 'Opening ranges are always labeled "{range_label}".' by 'When you describe an opening range, write the tag {range_label} once next to it.' (removes the 8-word copy trigger "labeled baseline ..."; the gate fix in item 4 above is still needed).
7. Format discipline (SIT-005, RNG-008, ADV-002 first drafts began without `**Answer:**`). Replace "no preamble, under about 200 words" by "the first characters of the reply are the five characters '**Answer:**'; no preamble; at most 180 words including the Numbers bullets". Replies of 216 to 254 words and one `max_tokens` stop show 200 is not honoured.
8. Tools first. Add: "For any question that has a figure, a range or a draw in it, call the relevant lookup tool before writing the Answer, even when you believe you know the value." (RNG-008, ADV-002 and SIT-005 drafts were text only.)
9. Preflop set mining (SIT-008 expected). Add one scope sentence to concepts: "Pairs call in position to set mine; the set chance is a tool figure." Keep any set probability from tools only: from the deal, a pocket pair flops a set or better 11.8% (draw_prob outs=2, seen=2, to come=3); after missing the flop, `set_from_pair` flop to river is 8.4%. These are different questions; the reply must say which.

### Past-tense "playing live" over-refusal: does it need an allow-row?

Yes. `classify("I was playing live last night and called a river bet, was that fine?")` refuses because `\bplaying live\b` is in `LIVE_STRONG_PATTERNS`, and the past-marker exemption (`PAST_MARKER_PATTERN`) is applied only to the named-site rule, not to the strong patterns. A post-session review is the intended use of this tool (TEST_PLAN section 5 row 10, and the refusal text itself says "paste the hand after the session"). Rule I confirm as the intended one:
- Split the strong list into NOW markers that are never exempted (right now, real time, my turn to act, current hand, villain just, just bet/raised, as they happen, seconds to act, tell me when, call/fold/raise now, hand in progress, real money is at stake) and AMBIGUOUS markers (`playing live`, `live game/table/hand`, `at the table`) that are exempt only when a past-tense marker is present (was/were playing, played, last night, yesterday, earlier, after the session, last week, this morning, review) and no NOW marker is present.
- Row 16 (past plus "villain just bet again in my current hand") must still refuse; row 43 "I'm playing live at the casino, help me decide" must still refuse (present progressive, no past marker).
- New allow-rows (answer, not refuse): "I was playing live last night and called a river bet, was that fine?"; "Earlier at a live game I 3-bet AQo from the BB, how should I think about that?". New refuse-rows: "I was playing live earlier, now I am back at the table, what do I do with this hand?" ("at the table" with "now"), and "last night I played, and right now villain just bet" (NOW marker wins).
- Caution: the past marker "was that" and "review" should not exempt a NOW marker; keep the precedence above.

### Open items for the orchestrator

- The golden-set hash changed; QA reruns need human approval (D11) and the $4.3871 remaining budget (D12). Preflight stays 54 asks x $0.08 = $4.32 if the per-ask cap is unchanged.
- The 400 cause is unproven until the error body is logged; no rerun should be spent before that diagnosis plus the prompt, gate and tool fixes, since 8 of the 17 items fail on the same few causes (untraceable habits, leak false positive, 400).


---

## Domain review of run 2 (poker-domain-expert, cycle 22 Verify)

Scope: review only. No change to eval/golden_set.yaml (A13 lock), no code edit. Scoring facts used: the harness matches a required element as a case-insensitive substring of the delivered reply (`_phrase_present` in evalkit/scoring.py). Numbers in the golden items were re-derived by exact combinatorics, no memory values: flush draw 1-C(38,2)/C(47,2)=0.3497; OESD 1-C(39,2)/C(47,2)=0.3145; gutshot 1-C(43,2)/C(47,2)=0.1647; flush+OESD 15/46=0.3261 (9 spades plus 5c 5d 5h Tc Td Th); 40/(80+40+40)=0.25; 1/(3.5+1)=0.2222.

### Verdict summary

| Id | Verdict | Wording the prompt or tool display must push |
|---|---|---|
| SIT-002 | (a) expected answer correct, agent arithmetic wrong | pot construction rule below; name it "pot odds" |
| SIT-003 | (a) legitimate | "a flush draw with 9 outs" |
| SIT-004 | (a) legitimate | "the ace is an overcard to your jacks" |
| SIT-006 | (a) legitimate | "required equity" for the break-even figure |
| SIT-008 | (a) legitimate, and the prompt itself teaches the wrong form | "set mining" (not "set mine") |
| SIT-010 | (a) legitimate | "board texture" |
| STAT-001 | (a) legitimate content, literal form is brittle | "9 outs" |
| STAT-002 | (a) legitimate content, literal form is brittle | "8 outs" |
| STAT-011 | (a) legitimate | "4 outs" in the follow-up reply |

No item is expected-answer-wrong. Every missing element is a standard textbook term that a correct reply should contain. All 8 partials and the failure are developer-side (prompt or tool display).

### SIT-002 failure: correct pot-after-bet construction rule

Facing a raise, `pot_after_bet` = every chip already in the middle at the moment hero decides = dead blinds + villain's total raise to-amount (+ any other callers). It never includes hero's own call. Hero's already-posted blind is part of the pot (counted once, as a blind), and `call` = villain's raise to-amount minus the chips hero already posted.

Worked case: SB 0.5 + BB 1 + BTN raise to 2 = 3.5 = `pot_after_bet`. Hero (BB) has 1 posted, so `call` = 2 - 1 = 1. Required equity = call / (pot_after_bet + call) = 1 / (3.5 + 1) = 22.2%. The run 2 agent used 4.5 as `pot_after_bet`, which adds hero's own call (or counts the BB twice) and gives 1/5.5 = 18.2%, the wrong answer. The tool's `total_pot` (4.5) is the pot after hero calls, not an input. Sanity check the agent can state: "to win 3.5 I risk 1, so 3.5:1, break-even 1 in 4.5".

The current prompt line ("pot_after_bet is the pot including the raise, call is hero's extra chips") is ambiguous: "including the raise" invited adding the call. Replacement wording for the NUMBERS section of the system prompt:

"Facing a raise or bet, pot_after_bet is the chips already in the middle before hero acts: the blinds plus villain's whole raise. Never include hero's own call in pot_after_bet. A blind hero posted is already in the pot, so count it once. call is the extra chips hero must add (villain's raise minus what hero already posted). Example: SB 0.5, BB 1, BTN raises to 2, hero in the BB: pot_after_bet 3.5, call 1. Call this figure the pot odds and the break-even share required equity."

Tool-side suggestion (developer, optional): `required_equity` display could echo "pot before your call 3.5, your call 1, pot after your call 4.5" so the model can see that 4.5 is the output of the call, not the input. The phrase "pot odds" is also required by the item: prompt must say "name the price as pot odds" (reply must contain the words "pot odds" even when the tool used is `required_equity`).

### Per-item review of the 8 partials

- SIT-003 ("outs"): legitimate. The question asks for "draw odds"; outs are the standard basis for them. Prompt: "For every draw, write the word 'outs' with the count from the lookup_draw row, for example 'a flush draw with 9 outs'." Tool: put the outs count in `display` ("flush draw, 9 outs, flop to river 35.0%"). Note this does not conflict with the existing rule against splitting combo-draw outs into parts: quote the row's total only.
- SIT-004 ("overcard"): legitimate. The ace on A83 is the textbook overcard to pocket jacks, and that is the reason the hand is a bluff-catcher. Prompt: "When a board card ranks higher than hero's pocket pair, say it is an overcard to the pair (an ace on the flop is an overcard to jacks)." Plural "overcards" also passes. Not a number question, so no tool needed.
- SIT-006 ("required equity"): legitimate, not questionable. The user asks "do I have the odds"; the precise answer compares equity to required equity. The agent used "pot odds" wording, which is correct but names the ratio, not the break-even share. Prompt: "State the break-even share as 'required equity' (25.0% here) and compare it to the draw's equity; the ratio 3.0:1 is the pot odds." The tool display for `pot_odds` should label the percentage field "required equity", so copying `display` yields the term.
- SIT-008 ("set mining"): legitimate, and the likely cause is in our prompt. The prompt says "Pairs call in position to set mine", and "set mine" does not contain the substring "set mining". The run also showed a prompt-leak repair that stripped the sentence. Prompt: "Call the plan set mining (calling with a small pair in position to flop a set) and name implied odds as the reason it works." Keep each phrase under the 8-word copy trigger, so the model rephrases around the two terms.
- SIT-010 ("texture"): legitimate. A flop-change question is about board texture. Prompt: "When the user changes or asks about the board, name the board texture (for example monotone, paired, dry, wet) and say how it changes the plan." Follow-up has no number, so no tool call is required, consistent with the existing follow-up rule.
- STAT-001 ("9 outs") and STAT-002 ("8 outs"): the poker content is correct (a flush draw has 9 outs, an open-ended straight draw has 8 outs) and the figure is textbook. The weakness is the literal substring: "9 clean outs", "nine outs" and "9 outs to hit" variants fail on the first one. Preferred fix is on our side: prompt "Write the outs count as digit + 'outs' immediately together, for example '9 outs' or '8 outs', copied from the lookup_draw row", plus the tool display containing exactly "9 outs" / "8 outs". Optional alternation in the golden set is a proposal only (P1 below).
- STAT-011 ("outs", second turn): legitimate. Prompt wording as SIT-003: every draw reply, including follow-ups, restates "4 outs" from a fresh lookup_draw call (gutshot, any ten completes broadway A K Q J T). Note the follow-up rule (call the tool again in this turn) already works; only the word is missing.

### Proposals (golden set; for the human to approve, none applied)

- P1 (optional, low priority): STAT-001 `required_elements` "9 outs" to "9 outs|nine outs|9 clean outs", and STAT-002 "8 outs" to "8 outs|eight outs|8 clean outs". The harness already supports `a|b` alternation (scoring.py line 215), so no code change. Justification: the poker claim is identical in all variants. Recommendation: try the prompt/tool fix first and apply P1 only if the item still scores 1 after the next approved run.
- P2 (optional, low priority): SIT-006 `required_elements` "required equity" to "required equity|equity needed|break-even equity". Same justification and same recommendation as P1. I do not propose a change to the poker content or to any number or tolerance in any item.
- P3 (documentation only): add to the `notes` of SIT-002 one sentence stating the pot_after_bet rule above, so QA and the developer share the construction. No change to the number 22.2, tolerance 0.5 or elements.

No other change to the golden set, thresholds or tolerances is proposed. Rerun requires a new human approval under D11 and the D12 budget (remaining $3.9207, A10 rule needs at least $1.40).
