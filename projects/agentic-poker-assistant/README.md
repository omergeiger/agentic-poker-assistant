# Poker study assistant

A local study assistant for No-Limit Hold'em 6-max 100bb cash games. Every number in an answer comes from a precomputed
table or a calculator tool, never from the model's memory. Design: `docs/DESIGN.md`. Requirements: `docs/PRD.md`.

## Setup (one command)

```
scripts/setup.sh
```

It creates `.venv`, installs the pinned requirements, puts the package on the venv's path with a `.pth` file (an editable
install without network or build tools, so `python -m poker_assistant` works from any directory), builds the C helper,
generates the statistics tables and installs the pinned Memory MCP server with npm (skipped, with a notice, when npm is
missing: memory then uses the local JSONL file).

## API key

Live mode needs `ANTHROPIC_API_KEY` in the environment, or a `KEY=VALUE` file outside the repo whose path is in
`POKER_ASSISTANT_KEY_FILE` (`.env.example` shows the variable name with a placeholder). There is no default key file. The project does not read a `.env` in its own tree. Mock
mode (`PSA_LLM=mock`) needs no key and no network. Never paste the key into chat, docs or commands.

## Run

```
.venv/bin/python -m poker_assistant chat                       # interactive
.venv/bin/python -m poker_assistant ask "what are my odds with a flush draw on the flop?"
.venv/bin/python -m poker_assistant serve                      # HTTP API on 127.0.0.1:8787, foreground, Ctrl-C stops it
.venv/bin/python -m poker_assistant memory                     # show saved memory
.venv/bin/python -m poker_assistant wipe                       # erase it (asks for y; --yes skips)
```

`serve` accepts `--host` and `--port` (or `PSA_HOST`, `PSA_PORT`). Endpoints: `GET /health`, `POST /chat`
(`{"session_id": "...", "message": "..."}`), `GET /memory`, `DELETE /memory`, `POST /session/end`. It binds 127.0.0.1 by default and has
no authentication in local mode, also when `--host` binds another address: keep it on localhost. Without a key, `serve` still starts: `/health` reports `"llm": "no_key"` and `/chat` returns 503.

```
curl -s localhost:8787/health
curl -s localhost:8787/chat -d '{"session_id":"me","message":"what is a flush draw?"}'
```

## Hosted API (iteration 2, paper design: `docs/DESIGN_HOSTED.md`)

Hosted mode is off by default. It is switched on with `PSA_HOSTED=1` plus `PSA_IAP_AUDIENCE` (the IAP audience string; startup
fails without it). Hosted mode also expects `PSA_MEMORY_BACKEND=none` (no persistent memory) and `PSA_TRACE_SINK=stdout`;
the Dockerfile sets both, `PSA_HOSTED=1` itself does not. Behind Google IAP the service reads the verified `x-goog-iap-jwt-assertion`; a missing or invalid identity is
401. Nothing here has been deployed; no cloud resource exists.

- Notice: the log notice is a separate `notice` field of the `POST /session` reply, never part of an answer. Exact text:

  > Notice: your questions and the assistant's answers, together with your Google account email, are logged for 30 days for operation and cost control, then deleted. Do not enter personal data or details of a live real-money hand. The assistant does not remember you between sessions.

- Sessions: `POST /session` returns 201 with `{"session_id": "...", "notice": "..."}`. The id is server-issued and bound to the
  caller's IAP email. `/chat` and `/session/end` with a missing, expired or another user's id return the same 404
  `session_not_found`. Hosted `/chat` never creates a session.
- Limits: 30 requests per minute (429 `rate_limited`), one question at a time (429 `busy`, `Retry-After`), and a global budget
  of 2.00 USD per UTC day (503 `service_budget_exceeded`, `Retry-After` is the seconds to the next UTC midnight; no model call is
  made). Clients must honor `Retry-After` and not retry a budget 503 in a loop. A full session table (50 sessions, 1 hour idle
  expiry) returns 503 `busy`.
- Web page: `GET /` (hosted only; local mode answers 404) returns one HTML page with inline CSS and JavaScript (no framework, no
  external resource, no login code: IAP has already signed the user in). The notice sits in a fixed bar at the top for the whole
  session, a new session starts on load and with the New session button, answers are shown as text (never as HTML), and on 429
  or 503 the page shows the `Retry-After` time and pauses sending until it has passed (no automatic retry). The page keeps no
  transcript in browser storage. Without a valid IAP identity `GET /` is 401.
- Container check: `python scripts/container_check.py` builds the image and runs it locally with `PSA_LLM=mock`, then removes
  the container and image (exit 0 pass, 1 fail, 2 Docker absent, 3 a container was left over).
- `GET /health` is lock-free and answers status only. Hosted `DELETE /memory` touches only the caller's sessions;
  with `PSA_MEMORY_BACKEND=none` the persistent memory store is off (traces are still logged, see Ops notes) and it returns `{"wiped": true}` without clearing them (`POST /session/end`
  drops a session).

### Ops notes

- A restart resets the counters. The window and the daily budget live in RAM, so a restart, a new revision, a crash or a scale to
  zero starts the day again at 2.00 USD. They are soft limits against mistakes. The real cap is the Anthropic Console workspace
  spend limit; set it below the monthly amount you accept. A 500 from an agent exception adds no cost to the counter.
- Switch `live_play_policy` with an env var as a new revision: set `PSA_LIVE_PLAY_POLICY=refuse` (or `warn`) on the service and
  deploy it as a new revision. The value is read at startup, any other value stops the start, and the revision change also
  resets the counters above.
- Logs: traces go to stdout and Cloud Logging `_Default` (30 days). There is no deletion on request; retention only, as the
  notice says. The admin can read the traces, including question text and the account email, for those 30 days. There is no memory volume (`PSA_MEMORY_BACKEND=none`).
- One user can fill the 50-slot session table with `POST /session` calls and block others for up to an hour; there is no
  per-user quota. The remedy is a restart (a new revision).
- A budget 503 and a `busy` 429 each use one slot of the per-minute window.

## Live-play policy

`live_play_policy` in `config/default.yaml` (or the env var `PSA_LIVE_PLAY_POLICY`) decides what happens to a question about a
hand being played right now. The input guardrail classifies it as live play in both modes; only the action differs.

- `warn` (default): the question is answered like any other, and every such reply ends with exactly: "This tool is intended as
  an offline study advisor. Using it during live real-money play may break your poker site's terms of service; that
  responsibility is yours." The responsible-gambling note still applies where relevant, and gambling encouragement stays blocked.
- `refuse`: the original behavior (D1): a canned refusal, no model call.

Switch with `PSA_LIVE_PLAY_POLICY=refuse .venv/bin/python -m poker_assistant serve` or by editing the yaml. Any other value is
rejected at startup. Prompt-injection and out-of-scope handling are the same in both modes. The eval harness always runs with
`refuse`, whatever the config says, so the locked golden set stays comparable across runs.

## Tests and smoke check

```
env -u ANTHROPIC_API_KEY PSA_LLM=mock .venv/bin/python -m pytest -q
PSA_LLM=mock .venv/bin/python scripts/smoke_test.py            # starts serve, checks /health and /chat, stops it, checks the port
```

The offline eval is `.venv/bin/python -m poker_assistant eval --mode mocked` (no key). A live eval spends API credits and
needs `--approve-live`.

No command leaves a process running in the background. Full local guide with troubleshooting: `docs/DEPLOY_LOCAL.md`.
