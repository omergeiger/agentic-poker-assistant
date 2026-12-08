"""JSON-lines trace (DESIGN section 8) with secret redaction. Every record passes through `redact`."""
from __future__ import annotations

import json
import re
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

KEY_PATTERN = re.compile(r"sk-ant-[A-Za-z0-9_-]+")
REDACTED = "[REDACTED]"
RESULT_SUMMARY_CHARS = 200
DRAFT_CHARS = 4000
MAX_RECORDS = 200          # in-process ring (DESIGN_HOSTED 7.5): a long-lived server must not grow without bound
TRACE_SINKS = ("file", "stdout", "both")


def redact(value: Any, secret: str | None = None) -> Any:
    """Replace the exact key value and any `sk-ant-` token in every string of a nested structure."""
    if isinstance(value, str):
        if secret:
            value = value.replace(secret, REDACTED)
        return KEY_PATTERN.sub(REDACTED, value)
    if isinstance(value, dict):
        return {redact(k, secret) if isinstance(k, str) else k: redact(v, secret) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, secret) for v in value]
    return value


def summarize(result: Any) -> str:
    text = result if isinstance(result, str) else json.dumps(result, default=str, sort_keys=True)
    return text[:RESULT_SUMMARY_CHARS]


class Tracer:
    """Writes each record to the sinks: `<trace_dir>/YYYY-MM-DD.jsonl` (sink `file` or `both`, when a directory is given)
    and one JSON line on stdout (sink `stdout` or `both`, flushed per line). The last `MAX_RECORDS` stay in `records`."""

    def __init__(self, trace_dir: Path | None = None, secret: str | None = None,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc), sink: str = "file",
                 max_records: int = MAX_RECORDS):
        if sink not in TRACE_SINKS:
            raise ValueError(f"trace sink must be one of {TRACE_SINKS}")
        self.trace_dir = Path(trace_dir) if trace_dir and sink != "stdout" else None
        self._stdout = sink in ("stdout", "both")
        self._secret, self._now = secret, now
        self.records: deque[dict] = deque(maxlen=max_records)
        self.user: str | None = None      # hosted: the verified caller email, set by the service while it serves that caller

    def record(self, session: str, trace_id: str, rtype: str, step: int = 0, **fields: Any) -> dict:
        now = self._now()
        rec = {"ts": now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z", "session": session,
               "trace_id": trace_id, "step": step, "type": rtype, "tool": None, "args": None, "result": None,
               "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "latency_ms": 0, "verdict": None}
        if self.user is not None:
            rec["user"] = self.user
        rec.update(fields)
        rec = redact(rec, self._secret)
        self.records.append(rec)
        line = json.dumps(rec, sort_keys=True)
        if self.trace_dir is not None:
            self.trace_dir.mkdir(parents=True, exist_ok=True)
            with (self.trace_dir / f"{now:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        if self._stdout:
            print(line, file=sys.stdout, flush=True)
        return rec
