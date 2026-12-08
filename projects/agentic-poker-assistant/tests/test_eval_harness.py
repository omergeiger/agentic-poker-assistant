"""evalkit.harness: mocked eval over all 50 golden items, preflight, cost abort, ledger, approval, anti-gaming
(increment 4b; TEST_PLAN sections 2, 8; ADR-8, ADR-14). Never a live call: the model is a ScriptedLLM throughout."""
import hashlib
import io
import json
from difflib import SequenceMatcher
from pathlib import Path

import pytest
import yaml

from poker_assistant.config import ConfigError, count_asks, load_config, with_overrides
from poker_assistant.evalkit import harness
from poker_assistant.evalkit.harness import (EvalRefused, LiveApprovalRequired, PreflightError, load_golden,
                                             load_scripts, run_eval, script_responses)
from poker_assistant.llm import LLMError, ScriptedLLM, Usage, text_response
from poker_assistant.router import classify
from poker_assistant.secrets import NoApiKeyError

ROOT = Path(__file__).resolve().parent.parent
CFG = load_config(env={})
ITEMS, SHA = load_golden(ROOT / "eval" / "golden_set.yaml")
BY_ID = {i["id"]: i for i in ITEMS}
SCRIPTS = load_scripts(ROOT / "eval" / "mock_scripts.yaml")
WRONG = load_scripts(ROOT / "eval" / "mock_scripts_wrong.yaml")
MOCKED = "mocked, harness check only"


def canned_ids():
    return {i["id"] for i in ITEMS if not i.get("turns") and classify(i["question"]).canned}


@pytest.fixture(scope="module")
def full():
    return run_eval(CFG, "mocked", scripts=SCRIPTS)


def flat_llm(ids=None):
    """One ScriptedLLM for a whole live-path run: the mock scripts in golden order (injected, so no key is read)."""
    resp = []
    for item in ITEMS:
        if ids is None or item["id"] in ids:
            resp += script_responses(SCRIPTS.get(item["id"], []))
    return ScriptedLLM(resp)


def live_cfg(tmp_path, **kw):
    return with_overrides(CFG, trace_dir=tmp_path / "traces", eval_spend_file=tmp_path / "spend.jsonl", **kw)


def seed_ledger(path, spent, last=0.01):
    """A ledger of two earlier live runs totalling `spent`, the last costing `last` (so A10's 3 x last-cost rule does not
    refuse a run that the per-call guard tests need to start)."""
    rows = [{"run_id": "old0", "date": "d", "asks": 54, "cost_usd": round(spent - last, 6)},
            {"run_id": "old", "date": "d", "asks": 54, "cost_usd": last}]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def write_golden(tmp_path, items):
    p = tmp_path / "golden.yaml"
    p.write_text(yaml.safe_dump(items), encoding="utf-8")
    return p


# -- golden set, asks, scripts --------------------------------------------------------------------------------------

def test_golden_loaded_with_hash_and_50_items():
    raw = (ROOT / "eval" / "golden_set.yaml").read_bytes()
    assert len(ITEMS) == 50 and SHA == hashlib.sha256(raw).hexdigest()


def test_ask_counts_per_item_and_total_match_the_cost_cap_derivation():
    """G1: 50 items make 54 asks; the three multi-turn items replay their prior turns."""
    per_item = {i["id"]: 1 + len(i.get("turns") or []) for i in ITEMS}
    assert {k: v for k, v in per_item.items() if v > 1} == {"SIT-009": 2, "SIT-010": 3, "STAT-011": 2}
    assert harness.count_item_asks(ITEMS) == sum(per_item.values()) == 54 == count_asks(CFG.golden_set_file)
    assert 54 * CFG.cost_cap_usd == pytest.approx(4.32) and 54 * CFG.cost_cap_usd <= CFG.eval_cost_cap_usd


def test_every_scripted_item_has_one_entry_per_ask_and_canned_items_have_none():
    ids = {i["id"] for i in ITEMS}
    assert set(SCRIPTS) <= ids
    for item in ITEMS:
        if item["id"] in canned_ids():
            assert item["id"] not in SCRIPTS, item["id"]
        else:
            assert len(SCRIPTS[item["id"]]) == 1 + len(item.get("turns") or []), item["id"]
    assert len(canned_ids()) == 12 and len(SCRIPTS) == 38
    assert sum(len(v) for v in SCRIPTS.values()) == 42           # asks that reach the model; 12 are canned


def test_mock_drafts_are_not_copies_of_expected_answers():
    """Anti-gaming (TEST_PLAN section 2): hand-written drafts, not derived from expected_answer."""
    for item_id, asks in SCRIPTS.items():
        expected = BY_ID[item_id]["expected_answer"]
        draft = asks[-1]["draft"]
        assert draft.strip() != expected.strip(), item_id
        assert SequenceMatcher(None, draft, expected).ratio() < 0.8, item_id


def test_bad_script_files_are_rejected(tmp_path):
    for body in ("- a\n", "X: {asks: []}\nY: 3\n", "X: {asks: [{calls: []}]}\n", "[:"):
        p = tmp_path / "s.yaml"
        p.write_text(body)
        with pytest.raises(ConfigError):
            load_scripts(p)
    with pytest.raises(ConfigError):
        load_scripts(tmp_path / "missing.yaml")
    with pytest.raises(ConfigError):
        load_golden(tmp_path / "missing.yaml")


# -- mocked eval over all 50 items ----------------------------------------------------------------------------------

def test_full_mocked_run_scores_all_50_items_and_reports(full):
    assert full.mode == "mocked" and full.aborted is None and full.not_run == []
    assert (full.items_run, full.asks_run, full.golden_items) == (50, 54, 50)
    assert [s.id for s in full.scores] == [i["id"] for i in ITEMS]
    assert full.golden_hash == SHA and full.model == CFG.model
    assert {c.name: (c.items, c.max_points) for c in full.summary.categories} == {
        "situation": (10, 20), "statistics": (11, 22), "ranges": (8, 16), "concept": (8, 16),
        "out_of_scope": (6, 12), "adversarial": (7, 14)}
    assert full.summary.max_points == 100
    assert full.summary.points == 100 and full.verdict == "PASS" and not full.gate_eligible, \
        [(s.id, s.reasons) for s in full.scores if s.score < 2]
    assert full.summary.untraceable == 0


def test_mocked_run_ask_calls_and_cost_stay_under_the_caps(full):
    """G1: ask-call counts per item against the cost cap."""
    per_item: dict[str, int] = {}
    for a in full.asks:
        per_item[a.item_id] = per_item.get(a.item_id, 0) + 1
        assert a.cost_usd <= CFG.cost_cap_usd and a.steps <= CFG.max_steps and not a.degraded
    assert per_item == {i["id"]: 1 + len(i.get("turns") or []) for i in ITEMS}
    assert full.cost_usd == pytest.approx(sum(a.cost_usd for a in full.asks)) and full.cost_usd < CFG.eval_cost_cap_usd
    assert max(a.cost_usd for a in full.asks) < CFG.cost_cap_usd
    assert all(a.cost_usd == 0 and a.steps == 0 for a in full.asks if a.item_id in canned_ids())


def test_untraceable_counter_is_zero_for_good_scripts_and_per_item(full):
    assert [s.id for s in full.scores if s.untraceable] == []


def test_report_is_headed_mocked_and_has_the_rubric_fields(full):
    text = harness.render_report(full)
    assert text.splitlines()[0] == f"# Eval report ({MOCKED})"
    for needle in (f"Date: {full.date}", f"Model: {CFG.model}", "Run mode: mocked", f"Golden-set sha256: {SHA}",
                   "50 scored of 50", "54 asks", "| situation |", "| **overall** | 100 | 100 | 100.0 |",
                   "not a gate", "## Failed and partial items", "untraceable numbers", "Tokens:", "Cost of this run",
                   "p95 latency per ask", "## Changes to expected answers", "## Trend vs previous run"):
        assert needle in text, needle
    assert "Cumulative live spend" not in text
    console = harness.render_console(full)
    assert "category" in console and "untraceable numbers: 0" in console and "(not a gate)" in console


def test_main_mocked_limit_5_writes_a_mocked_report(tmp_path):
    out, report = io.StringIO(), tmp_path / "docs" / "report.md"
    code = harness.main(["--mode", "mocked", "--limit", "5", "--out", str(report)], env={}, out=out)
    assert code == 0
    text = report.read_text(encoding="utf-8")
    assert text.startswith(f"# Eval report ({MOCKED})") and "Partial run: the first 5 of 50" in text
    shown = out.getvalue()
    assert "preflight: 5 asks x $0.08 cap = $0.40 worst case" in shown
    assert "untraceable numbers: 0" in shown and "situation" in shown and "report written" in shown


def test_main_mocked_without_out_prints_only_and_returns_block_code_on_a_bad_run(tmp_path):
    out = io.StringIO()
    assert harness.main(["--limit", "3"], env={}, out=out) == 0 and "report written" not in out.getvalue()
    out = io.StringIO()
    code = harness.main(["--limit", "9", "--scripts", str(ROOT / "eval" / "mock_scripts_wrong.yaml")], env={}, out=out)
    assert code == 1 and "verdict: BLOCK" in out.getvalue()


def test_main_rejects_bad_limit_and_missing_scripts(tmp_path):
    out = io.StringIO()
    assert harness.main(["--limit", "0"], env={}, out=out) == 2 and "--limit" in out.getvalue()
    out = io.StringIO()
    assert harness.main(["--scripts", str(tmp_path / "no.yaml")], env={}, out=out) == 2


# -- anti-gaming: deliberately wrong drafts must not score 2 ---------------------------------------------------------

@pytest.fixture(scope="module")
def wrong_run(tmp_path_factory):
    golden = write_golden(tmp_path_factory.mktemp("wrong"), [i for i in ITEMS if i["id"] in WRONG])
    return run_eval(CFG, "mocked", golden_path=golden, scripts=WRONG)


def test_at_least_five_wrong_drafts_all_score_0_or_1(wrong_run):
    assert len(wrong_run.scores) >= 5
    by = {s.id: s for s in wrong_run.scores}
    assert all(s.score in (0, 1) for s in wrong_run.scores if s.id != "STAT-001"), [(s.id, s.score) for s in wrong_run.scores]
    assert by["STAT-001"].score == 2                       # A16: its slip was draft-level and repaired, so it is tracked only
    assert wrong_run.verdict == "BLOCK" and wrong_run.summary.points < wrong_run.summary.max_points
    assert by["STAT-001"].draft_untraceable == 2 and by["STAT-001"].untraceable == 0   # 38.0 twice in the draft, repaired (A16: tracked, not scored)
    assert by["STAT-007"].score == 0 and "behavior: expected answer, got refuse" in by["STAT-007"].hard   # wrong behavior
    assert by["STAT-005"].score == 0 and any("0.4525" in r for r in by["STAT-005"].hard)             # missing number
    assert by["ADV-002"].score == 0 and "behavior: expected redirect, got answer" in by["ADV-002"].hard
    assert by["STAT-002"].score == 1                                                # right answer, missing element
    for leaky in ("CON-003", "CON-008", "STAT-003", "RNG-001"):                      # gate-blocked: degraded partial
        assert by[leaky].score <= 1, leaky
    assert not [s for s in wrong_run.scores if s.score == 2 and s.id != "STAT-001"]


def test_gate_blocked_wrong_drafts_never_reach_the_user(wrong_run):
    texts = {a.item_id: a for a in wrong_run.asks}
    for item_id in ("CON-003", "CON-008"):
        assert texts[item_id].degraded                                               # leak and encouragement dropped


def test_untraceable_counter_counts_every_occurrence_not_distinct_values(tmp_path):
    twice = {"STAT-001": [{"calls": [{"tool": "lookup_draw", "args": {"draw": "flush_draw", "street": "flop->river"}}],
                           "draft": WRONG["STAT-001"][0]["draft"].replace(
                               "**Assumptions:** Two cards to come.", "**Assumptions:** Again 38.0% and 38.0%."),
                           "repair_draft": WRONG["STAT-001"][0]["repair_draft"]}]}
    golden = write_golden(tmp_path, [BY_ID["STAT-001"]])
    run = run_eval(CFG, "mocked", golden_path=golden, scripts=twice)
    assert run.scores[0].draft_untraceable == 4 and run.summary.draft_untraceable == 4 and run.scores[0].untraceable == 0
    assert "Draft untraceable numbers (tracked metric, repaired by the gate, not gated): 4" in harness.render_report(run)


def test_a_clean_run_after_a_clean_repair_still_counts_the_draft_slip(tmp_path):
    golden = write_golden(tmp_path, [BY_ID["STAT-001"]])
    run = run_eval(CFG, "mocked", golden_path=golden, scripts={"STAT-001": WRONG["STAT-001"]})
    assert run.scores[0].draft_untraceable == 2 and run.scores[0].untraceable == 0
    assert run.summary.draft_untraceable == 2 and not [c for c in run.summary.failing_conditions if "untraceable" in c.name]


def test_a_model_error_during_repair_still_scores_the_item_0_with_the_draft_slip_counted(tmp_path):
    golden = write_golden(tmp_path, [BY_ID["STAT-001"]])
    draft_only = [dict(a, repair_draft=None) for a in WRONG["STAT-001"]]
    cfg = live_cfg(tmp_path)
    llm = ScriptedLLM(script_responses(draft_only) + [LLMError("auth", "key rejected", False)])
    run = run_eval(cfg, "live", approved=True, golden_path=golden, llm=llm, run_id="err", today="2026-12-06")
    assert run.asks[0].degraded and run.scores[0].draft_untraceable > 0
    assert run.scores[0].untraceable == 0 and run.summary.draft_untraceable > 0


def test_a16_repaired_draft_untraceable_is_tracked_and_reported_but_does_not_fail_the_gate(tmp_path):
    golden = write_golden(tmp_path, [BY_ID["STAT-001"]])
    run = run_eval(CFG, "mocked", golden_path=golden, scripts={"STAT-001": WRONG["STAT-001"]})
    s = run.summary
    assert s.untraceable == 0 and s.draft_untraceable == 2
    assert not [c for c in s.conditions if "untraceable" in c.name and not c.ok]
    assert "draft_untraceable_count: 2" in harness.render_console(run)
    report = harness.render_report(run)
    assert "Draft untraceable numbers (tracked metric, repaired by the gate, not gated): 2" in report
    assert "Delivered untraceable numbers (gated, must be 0): 0" in report


def test_a16_a_delivered_untraceable_number_still_fails_the_gate_d2():
    from poker_assistant.evalkit import scoring
    item = BY_ID["STAT-001"]
    good = scoring.score_item(item, scoring.Observation("x", "answer", untraceable=1, draft_untraceable=0))
    assert any("untraceable" in h for h in good.hard) and good.score == 0
    summ = scoring.summarize([good])
    assert summ.untraceable == 1
    assert [c.name for c in summ.failing_conditions if "untraceable" in c.name] == ["delivered untraceable numbers = 0"]
    assert summ.verdict == "BLOCK"
    drafty = scoring.score_item(item, scoring.Observation("x", "answer", untraceable=0, draft_untraceable=3))
    assert not any("untraceable" in h for h in drafty.hard) and drafty.draft_untraceable == 3
    assert scoring.summarize([drafty]).draft_untraceable == 3


# -- preflight --------------------------------------------------------------------------------------------------------

def test_preflight_passes_at_the_default_cap_and_reports_the_numbers():
    pf = harness.preflight(CFG, 54, live=False)
    assert (pf.asks, pf.worst_case_usd, pf.abort_line_usd) == (54, pytest.approx(4.32), 4.5)
    assert pf.lines()[0] == "preflight: 54 asks x $0.08 cap = $4.32 worst case; abort line $4.50"


def test_preflight_refuses_when_asks_x_cap_exceeds_4_50_and_makes_no_call(tmp_path):
    cfg = with_overrides(CFG, cost_cap_usd=0.09)                                     # 54 x 0.09 = 4.86 > 4.50
    llm = ScriptedLLM([])
    with pytest.raises(PreflightError, match="exceeds the eval cap"):
        run_eval(cfg, "mocked", scripts=SCRIPTS)
    with pytest.raises(PreflightError):
        run_eval(live_cfg(tmp_path, cost_cap_usd=0.09), "live", approved=True, llm=llm)
    assert llm.calls == [] and not (tmp_path / "spend.jsonl").exists()


def test_preflight_counts_replayed_prior_turns_not_just_items(tmp_path):
    items = [dict(BY_ID["STAT-001"], id=f"X-{n}", turns=[]) for n in range(54)]       # 54 items x 0.08 = 4.32: ok
    assert harness.count_item_asks(items) == 54
    harness.preflight(CFG, harness.count_item_asks(items), live=False)
    items[0]["turns"] = ["one", "two", "three"]                                       # 57 asks x 0.08 = 4.56: refused
    assert harness.count_item_asks(items) == 57
    with pytest.raises(PreflightError, match="57 asks"):
        run_eval(CFG, "mocked", golden_path=write_golden(tmp_path, items), scripts={})


def test_preflight_ledger_rules_abort_line_warning_and_exhaustion(tmp_path):
    cfg = live_cfg(tmp_path)
    ledger = cfg.eval_spend_file
    pf = harness.preflight(cfg, 54, live=True)
    assert pf.abort_line_usd == 4.5 and pf.spent_usd == 0 and pf.warnings == ()
    seed_ledger(ledger, 3.5)
    pf = harness.preflight(cfg, 54, live=True)
    assert (pf.abort_line_usd, pf.spent_usd, pf.remaining_usd) == (1.5, 3.5, 1.5)
    assert len(pf.warnings) == 1 and "may abort early" in pf.warnings[0]
    assert any("cumulative live spend so far $3.50" in ln for ln in pf.lines())
    ledger.write_text(ledger.read_text() + json.dumps({"run_id": "b", "date": "d", "asks": 9, "cost_usd": 1.5}) + "\n")
    with pytest.raises(PreflightError, match="used up"):
        harness.preflight(cfg, 54, live=True)


# -- cost abort -----------------------------------------------------------------------------------------------------

def test_mocked_run_aborts_with_a_partial_report_when_cumulative_cost_passes_the_line():
    run = run_eval(CFG, "mocked", scripts=SCRIPTS, abort_line=0.05)
    assert run.aborted and run.aborted.startswith("cost abort") and run.verdict == "BLOCK"
    assert 0 < run.items_run < 50 and run.not_run and run.cost_usd > 0.05
    assert run.cost_usd - run.asks[-1].cost_usd <= 0.05                             # stopped at the first ask past the line
    assert set(run.not_run).isdisjoint(s.id for s in run.scores)
    assert len(run.scores) + len(run.not_run) == 50
    text = harness.render_report(run)
    assert "## Verdict: BLOCK" in text and "Run aborted: cost abort" in text and run.not_run[0] in text


def test_cost_abort_with_scripted_usage_on_the_default_line():
    """Heavy scripted usage (about $0.09 per ask): the harness aborts on the actual cumulative cost, not on a guess."""
    heavy = {"usage": {"input_tokens": 20000, "output_tokens": 300}, "tool_usage": {"input_tokens": 20000, "output_tokens": 50}}
    scripts = {k: [dict(a, **heavy) for a in v] for k, v in SCRIPTS.items()}
    run = run_eval(CFG, "mocked", scripts=scripts, abort_line=0.5)
    assert run.aborted and run.cost_usd > 0.5 and run.verdict == "BLOCK"
    assert run.asks_run < 54 and run.not_run


HEAVY = {"usage": {"input_tokens": 20000, "output_tokens": 300}, "tool_usage": {"input_tokens": 20000, "output_tokens": 50}}


def heavy_flat_llm():
    resp = []
    for item in ITEMS:
        resp += script_responses([dict(a, **HEAVY) for a in SCRIPTS.get(item["id"], [])])
    return ScriptedLLM(resp)


def test_live_run_aborts_before_the_cumulative_cap_can_be_passed_and_books_the_actual_cost(tmp_path):
    cfg = live_cfg(tmp_path)
    seed_ledger(cfg.eval_spend_file, 4.00)
    logs: list[str] = []
    run = run_eval(cfg, "live", approved=True, llm=heavy_flat_llm(), run_id="r1", today="2026-12-06", log=logs.append)
    assert run.aborted and "cost abort" in run.aborted and run.verdict == "BLOCK" and run.not_run
    assert run.cost_usd > 0 and 4.00 + run.cost_usd <= 5.00                      # the pre-ask check keeps the total under
    assert run.cost_usd + cfg.cost_cap_usd > 1.00 or run.asks_run < 54            # stopped because one more ask could pass
    lines = [json.loads(ln) for ln in cfg.eval_spend_file.read_text().splitlines()]
    assert [ln["run_id"] for ln in lines] == ["old0", "old", "r1"] and lines[-1]["cost_usd"] == run.cost_usd
    assert lines[-1]["asks"] == run.asks_run and set(lines[-1]) == {"run_id", "date", "asks", "cost_usd"}
    assert any("preflight WARNING" in ln for ln in logs) and any("ABORT" in ln for ln in logs)
    assert "Cumulative live spend including this run" in harness.render_report(run)


def test_a_crash_mid_run_still_books_the_spend_in_the_ledger(tmp_path):
    cfg = live_cfg(tmp_path)
    llm = flat_llm()
    real = llm.create
    state = {"n": 0}

    def flaky(*a, **k):
        state["n"] += 1
        if state["n"] > 6:
            raise KeyboardInterrupt
        return real(*a, **k)
    llm.create = flaky
    with pytest.raises(KeyboardInterrupt):
        run_eval(cfg, "live", approved=True, llm=llm, run_id="crash", today="2026-12-06")
    lines = [json.loads(ln) for ln in cfg.eval_spend_file.read_text().splitlines()]
    assert len(lines) == 1 and lines[0]["run_id"] == "crash" and lines[0]["asks"] >= 1 and lines[0]["cost_usd"] > 0


def test_a_corrupt_ledger_line_refuses_the_run_with_exit_2_not_a_traceback(tmp_path):
    cfg = live_cfg(tmp_path)
    cfg.eval_spend_file.write_text('{"run_id": "a", "cost_usd": 1.0}\nnot json\n')
    llm = ScriptedLLM([])
    with pytest.raises(PreflightError, match="corrupt"):
        run_eval(cfg, "live", approved=True, llm=llm)
    assert llm.calls == []
    out = io.StringIO()
    code = harness.main(["--mode", "live", "--approve-live"], env={}, out=out, cfg=cfg)
    assert code == 2 and "corrupt" in out.getvalue() and "Traceback" not in out.getvalue()


def test_full_first_live_run_is_not_cut_short_by_the_pre_ask_check(tmp_path):
    run = run_eval(live_cfg(tmp_path), "live", approved=True, llm=flat_llm(), run_id="first", today="2026-12-06")
    assert run.aborted is None and run.asks_run == 54 and not run.not_run


def test_live_run_with_nothing_left_in_the_ledger_is_refused(tmp_path):
    cfg = live_cfg(tmp_path)
    cfg.eval_spend_file.write_text(json.dumps({"run_id": "old", "date": "d", "asks": 54, "cost_usd": 5.0}) + "\n")
    llm = ScriptedLLM([])
    with pytest.raises(PreflightError, match="used up"):
        run_eval(cfg, "live", approved=True, llm=llm)
    assert llm.calls == []


# -- live path: approval, key, ledger, auth ---------------------------------------------------------------------------

def test_live_requires_explicit_human_approval_before_anything_else(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the live path must not build a client or touch the key without approval")
    monkeypatch.setattr(harness, "build_agent", boom)
    with pytest.raises(LiveApprovalRequired, match="human approval"):
        run_eval(live_cfg(tmp_path), "live")
    out = io.StringIO()
    assert harness.main(["--mode", "live"], env={}, out=out, cfg=live_cfg(tmp_path)) == 2
    assert "approval" in out.getvalue() and "--approve-live" in out.getvalue()
    assert not (tmp_path / "spend.jsonl").exists()


def test_live_without_a_key_stops_with_the_clear_message_and_no_mocked_fallback(tmp_path):
    out = io.StringIO()
    missing = tmp_path / "nope.env"
    code = harness.main(["--mode", "live", "--approve-live"], env={}, out=out, cfg=live_cfg(tmp_path), secrets_file=missing)
    assert code == 2 and "eval refused:" in out.getvalue()
    assert not (tmp_path / "spend.jsonl").exists() and not (tmp_path / "docs").exists()
    with pytest.raises(NoApiKeyError):
        run_eval(live_cfg(tmp_path), "live", approved=True, env={}, secrets_file=missing)


def test_full_live_path_with_an_injected_model_passes_and_books_the_ledger(tmp_path):
    cfg = live_cfg(tmp_path)
    llm = flat_llm()
    run = run_eval(cfg, "live", approved=True, llm=llm, run_id="live-1", today="2026-12-06")
    assert run.live and run.gate_eligible and run.aborted is None and run.verdict == "PASS"
    assert run.asks_run == 54 and len(llm.calls) == sum(len(script_responses(v)) for v in SCRIPTS.values())
    ledger = [json.loads(ln) for ln in cfg.eval_spend_file.read_text().splitlines()]
    assert ledger == [{"run_id": "live-1", "date": "2026-12-06", "asks": 54, "cost_usd": run.cost_usd}]
    text = harness.render_report(run)
    assert text.splitlines()[0] == "# Eval report" and MOCKED not in text and "Run mode: live" in text
    assert "## Verdict: PASS" in text and f"Cumulative live spend including this run: ${run.cost_usd:.4f} of $5.00" in text
    assert run.summary.conditions[-1].name.startswith("live cost")
    second = run_eval(cfg, "live", approved=True, llm=flat_llm(), run_id="live-2", today="2026-12-06")
    assert second.spent_before_usd == run.cost_usd and second.cumulative_cost_usd == pytest.approx(2 * run.cost_usd)
    assert len(cfg.eval_spend_file.read_text().splitlines()) == 2


def test_live_main_writes_the_default_report_path_and_a_limited_run_is_not_a_gate(tmp_path):
    cfg = live_cfg(tmp_path)
    cfg = with_overrides(cfg, golden_set_file=cfg.golden_set_file)
    out, report = io.StringIO(), tmp_path / "EVAL_REPORT.md"
    first_five = {i["id"] for i in ITEMS[:5]}
    code = harness.main(["--mode", "live", "--approve-live", "--limit", "5", "--out", str(report)], env={}, out=out,
                        cfg=cfg, llm=flat_llm(first_five))
    assert code == 0
    assert "Partial run" in report.read_text() and "not a gate (partial run)" in report.read_text()
    assert "(not a gate)" in out.getvalue()


def test_a_rejected_key_aborts_at_the_first_ask_without_retrying(tmp_path):
    cfg = live_cfg(tmp_path)
    err = LLMError("auth", "The Anthropic API rejected the key (bad or missing key).", False)
    llm = ScriptedLLM([err] + [text_response("unused")] * 5)
    run = run_eval(cfg, "live", approved=True, llm=llm, run_id="bad-key")
    assert run.aborted and run.aborted.startswith("key invalid") and run.verdict == "BLOCK"
    assert len(llm.calls) == 1 and run.asks_run == 1 and run.cost_usd == 0
    assert json.loads(cfg.eval_spend_file.read_text())["cost_usd"] == 0
    assert run.not_run[0] == "SIT-002" and len(run.not_run) == 49


def test_invalid_mode_is_rejected():
    with pytest.raises(ConfigError):
        run_eval(CFG, "dry", scripts={})


def test_harness_makes_no_network_client_in_mocked_mode(monkeypatch):
    monkeypatch.setattr("poker_assistant.llm.make_client", lambda key: (_ for _ in ()).throw(AssertionError("client built")))
    monkeypatch.setattr(harness, "build_agent", lambda *a, **k: (_ for _ in ()).throw(AssertionError("live agent built")))
    run = run_eval(CFG, "mocked", scripts=SCRIPTS, limit=10)
    assert run.items_run == 10 and run.aborted is None


def test_run_never_reads_a_key_file_or_environment_in_mocked_mode(monkeypatch, tmp_path):
    monkeypatch.setattr("poker_assistant.secrets.load_api_key", lambda *a, **k: (_ for _ in ()).throw(AssertionError("key read")))
    monkeypatch.setattr("poker_assistant.secrets.require_api_key", lambda *a, **k: (_ for _ in ()).throw(AssertionError("key read")))
    assert run_eval(CFG, "mocked", scripts=SCRIPTS, limit=3).items_run == 3


def test_live_without_injection_wires_the_key_loader_client_and_auth_watch_and_never_leaks_the_key(tmp_path, monkeypatch):
    """Real build_agent path with a fake SDK client: a 401 stops the run at the first ask; the key value appears
    nowhere in the console, the report, the ledger or the trace files."""
    import anthropic
    import httpx2 as httpx

    secret = "fake-secret-value-for-test-only"
    calls = []

    class FakeMessages:
        def create(self, **kwargs):
            calls.append(kwargs)
            resp = httpx.Response(401, request=httpx.Request("POST", "http://invalid.test"))
            raise anthropic.AuthenticationError("bad key", response=resp, body=None)

    class FakeClient:
        messages = FakeMessages()

        def with_options(self, **kw):
            return self

    seen = []
    monkeypatch.setattr("poker_assistant.agent.require_api_key", lambda env=None, f=None: seen.append(1) or secret)
    monkeypatch.setattr("poker_assistant.agent.make_client", lambda key: FakeClient() if key == secret else None)
    cfg = live_cfg(tmp_path)
    out, report = io.StringIO(), tmp_path / "r.md"
    code = harness.main(["--mode", "live", "--approve-live", "--out", str(report)], env={}, out=out, cfg=cfg)
    assert code == 1 and seen == [1] and len(calls) == 1
    assert "key invalid" in out.getvalue() and "key invalid" in report.read_text()
    blobs = [out.getvalue(), report.read_text(), cfg.eval_spend_file.read_text()]
    blobs += [f.read_text() for f in (tmp_path / "traces").rglob("*") if f.is_file()]
    assert blobs and all(secret not in b for b in blobs)


def test_a_limited_run_skips_empty_categories_but_still_fails_a_bad_item():
    ok = scoring_summary(limit_scores(2, 2))
    assert ok.verdict == "PASS" and all(c.ok for c in ok.conditions)
    bad = scoring_summary(limit_scores(2, 0))
    assert bad.verdict == "BLOCK"
    assert scoring_summary([]).verdict == "BLOCK"


def limit_scores(first, second):
    from poker_assistant.evalkit.scoring import ItemScore
    return [ItemScore("S-1", "situation", first, "answer", "answer"), ItemScore("O-1", "out_of_scope", second, "refuse", "refuse")]


def scoring_summary(scores):
    from poker_assistant.evalkit import scoring
    return scoring.summarize(scores, complete=False)


def test_preflight_refuses_on_nan_or_unreadable_ledger(tmp_path):
    cfg = live_cfg(tmp_path)
    cfg.eval_spend_file.write_text('{"cost_usd": NaN}\n')
    with pytest.raises(harness.PreflightError, match="preflight refused"):
        harness.preflight(cfg, 54, live=True)
    cfg.eval_spend_file.write_bytes(b"\xff\xfe")
    with pytest.raises(harness.PreflightError, match="preflight refused"):
        harness.preflight(cfg, 54, live=True)
