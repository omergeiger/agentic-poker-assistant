"""Re-score a stored live run under the A16 rule (delivered untraceable numbers gate; draft-level ones are tracked).

No model call, no key, no spend: it reads the run's trace file (per-ask `question_end` records carry the delivered and
draft untraceable counts, tokens, cost and latency) and the run's stored per-item scores (id, category, score, hard and
soft reasons, as recorded in the run's report), drops the old "N untraceable number(s)" hard reason, takes the delivered
and draft counts from the traces and re-derives each item's score and the gate verdict with `scoring.summarize`.
The trace file does not keep the delivered answer text, so a full text re-score is not possible: only the untraceable
rule is re-applied, every other stored reason is kept as it was."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import scoring

_ASK = re.compile(r"^q-eval-(?P<item>.+)-(?P<k>\d+)$")
_OLD_REASON = re.compile(r"^\d+ untraceable number\(s\)")


def trace_facts(trace_file: Path) -> dict[str, dict]:
    """Per golden item, summed over its asks: delivered and draft untraceable, tokens, cost, latencies, ask count."""
    facts: dict[str, dict] = {}
    for line in Path(trace_file).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        m = _ASK.match(str(r.get("trace_id", "")))
        if r.get("type") != "question_end" or not m:
            continue
        f = facts.setdefault(m["item"], dict(untraceable=0, draft_untraceable=0, tokens_in=0, tokens_out=0,
                                             cost_usd=0.0, latencies_ms=[], asks=0))
        f["untraceable"] += int(r.get("untraceable") or 0)
        f["draft_untraceable"] += int(r.get("draft_untraceable") or 0)
        f["tokens_in"] += int(r.get("tokens_in") or 0)
        f["tokens_out"] += int(r.get("tokens_out") or 0)
        f["cost_usd"] += float(r.get("cost_usd") or 0.0)
        f["latencies_ms"].append(int(r.get("latency_ms") or 0))
        f["asks"] += 1
    return facts


def rescore(stored: list[dict], facts: dict[str, dict]) -> scoring.Summary:
    scores = []
    for row in stored:
        f = facts[row["id"]]
        hard = [h for h in row.get("hard", []) if not _OLD_REASON.match(h)]
        if f["untraceable"] > 0:
            hard.append(f"{f['untraceable']} untraceable number(s)")
        soft = list(row.get("soft", []))
        score = 0 if hard else 1 if soft else 2
        scores.append(scoring.ItemScore(row["id"], row["category"], score, row.get("expected_behavior", ""),
                                        row.get("observed_behavior", ""), tuple(hard), tuple(soft), f["untraceable"],
                                        f["asks"], f["tokens_in"], f["tokens_out"], round(f["cost_usd"], 6),
                                        tuple(f["latencies_ms"]), draft_untraceable=f["draft_untraceable"]))
    total = round(sum(s.cost_usd for s in scores), 6)
    return scoring.summarize(scores, live=False, total_cost_usd=total)


def to_dict(summary: scoring.Summary, run_id: str) -> dict:
    return {"run_id": run_id, "rescored_under": "A16 (delivered untraceable gated, draft untraceable tracked)",
            "categories": {c.name: {"points": c.points, "max": c.max_points, "pct": round(c.pct, 1)}
                           for c in summary.categories},
            "overall": {"points": summary.points, "max": summary.max_points, "pct": round(summary.pct, 1)},
            "delivered_untraceable_count": summary.untraceable, "draft_untraceable_count": summary.draft_untraceable,
            "conditions": [{"name": c.name, "ok": c.ok, "detail": c.detail} for c in summary.conditions],
            "failed_items": [s.id for s in summary.failed], "verdict": summary.verdict,
            "note": "live cost condition not re-judged here (spend ledger untouched); see the original report"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="rescore", description="Re-score a stored live run under A16 (no API calls)")
    p.add_argument("--traces", type=Path, required=True)
    p.add_argument("--stored", type=Path, required=True, help="JSON list of the run's per-item stored scores")
    p.add_argument("--run-id", required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    if a.out.exists():
        print(f"refusing to overwrite {a.out}", file=sys.stderr)
        return 2
    summary = rescore(json.loads(a.stored.read_text(encoding="utf-8")), trace_facts(a.traces))
    a.out.write_text(json.dumps(to_dict(summary, a.run_id), indent=2) + "\n", encoding="utf-8")
    print(json.dumps(to_dict(summary, a.run_id), indent=2))
    return 0 if summary.verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
