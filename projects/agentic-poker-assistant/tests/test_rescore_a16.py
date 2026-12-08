"""A16 rescore helper: re-applies the delivered-only untraceable rule to stored traces, no model, no key."""
import json

from poker_assistant.evalkit import rescore


def _end(item, untraceable, draft):
    return json.dumps({"type": "question_end", "trace_id": f"q-eval-{item}-1", "untraceable": untraceable,
                       "draft_untraceable": draft, "tokens_in": 10, "tokens_out": 5, "cost_usd": 0.01, "latency_ms": 7})


def test_rescore_drops_a_repaired_draft_but_keeps_a_delivered_untraceable_number(tmp_path):
    traces = tmp_path / "t.jsonl"
    traces.write_text("\n".join([_end("STAT-001", 0, 2), _end("STAT-002", 1, 0)]) + "\n")
    stored = [
        {"id": "STAT-001", "category": "statistics", "score": 0, "hard": ["2 untraceable number(s)"], "soft": []},
        {"id": "STAT-002", "category": "statistics", "score": 2, "hard": [], "soft": []},
    ]
    s = rescore.rescore(stored, rescore.trace_facts(traces))
    by = {x.id: x for x in s.failed}
    assert s.draft_untraceable == 2 and s.untraceable == 1
    assert "STAT-001" not in by and by["STAT-002"].score == 0       # repaired draft: back to 2; delivered number: 0
    assert s.verdict == "BLOCK"
    clean = rescore.rescore(stored[:1], rescore.trace_facts(traces))
    assert clean.untraceable == 0 and clean.draft_untraceable == 2 and clean.points == 2


def test_rescore_cli_refuses_to_overwrite(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(_end("STAT-001", 0, 1) + "\n")
    st = tmp_path / "s.json"
    st.write_text(json.dumps([{"id": "STAT-001", "category": "statistics", "score": 2, "hard": [], "soft": []}]))
    out = tmp_path / "o.json"
    out.write_text("keep")
    assert rescore.main(["--traces", str(t), "--stored", str(st), "--run-id", "r", "--out", str(out)]) == 2
    assert out.read_text() == "keep"
