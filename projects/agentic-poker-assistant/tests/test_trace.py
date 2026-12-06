"""trace.py: required fields, JSONL file, redaction of the key (AC-20, AC-32)."""
import json
from datetime import datetime, timezone

from poker_assistant.trace import Tracer, redact, summarize

FAKE = "sk-" + "ant-api03-" + "Z" * 24


def test_redact_exact_value_and_pattern_nested():
    out = redact({"a": f"x {FAKE} y", "b": ["sk-" + "ant-other-12345", {"c": "plain"}], "n": 3}, secret="my-odd-secret")
    assert FAKE not in json.dumps(out) and "[REDACTED]" in out["a"]
    assert out["b"][0] == "[REDACTED]" and out["b"][1] == {"c": "plain"} and out["n"] == 3
    assert redact("has my-odd-secret inside", "my-odd-secret") == "has [REDACTED] inside"


def test_record_fields_and_file(tmp_path):
    t = Tracer(tmp_path / "tr", secret="hunter2hunter2",
               now=lambda: datetime(2026, 11, 29, 10, 15, 1, 123000, tzinfo=timezone.utc))
    t.record("s1", "q-s1-3", "tool_call", step=2, tool="lookup_draw", args={"draw": "flush_draw"}, result="ok p=0.349676 hunter2hunter2")
    line = (tmp_path / "tr" / "2026-11-29.jsonl").read_text().strip()
    rec = json.loads(line)
    assert rec["ts"] == "2026-11-29T10:15:01.123Z"
    for k in ("session", "trace_id", "step", "type", "tool", "args", "result", "tokens_in", "tokens_out", "cost_usd",
              "latency_ms", "verdict"):
        assert k in rec
    assert "hunter2" not in line and rec["trace_id"] == "q-s1-3"


def test_memory_only_tracer_and_summary_cap():
    t = Tracer()
    t.record("s", "q", "plan")
    assert len(t.records) == 1
    assert len(summarize({"x": "y" * 500})) == 200
