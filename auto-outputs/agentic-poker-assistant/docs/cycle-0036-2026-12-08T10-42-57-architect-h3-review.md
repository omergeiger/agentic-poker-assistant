# Architect: H3 review

Verdict: APPROVED. Accepted deviations: budget 503 and busy consume a window slot; a 500 adds no cost (Console limit is the hard ceiling); lost lock race gives busy at zero cost.
Follow-ups: (a) 500 leaves budget unchanged test, (b) /session works when budget exhausted [both closed by QA]; (c) README ops (H4): restart resets counter, Console limit is real cap; (d) H6 honors Retry-After on budget 503 (up to 24h) with message; (e) hosted /health status-only.
