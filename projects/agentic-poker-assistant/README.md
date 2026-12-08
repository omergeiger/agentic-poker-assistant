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

Live mode needs `ANTHROPIC_API_KEY` in the environment, or in `a local key file outside the repo` (outside the
repo; `.env.example` shows the variable name with a placeholder). The project does not read a `.env` in its own tree. Mock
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
(`{"session_id": "...", "message": "..."}`), `GET /memory`, `DELETE /memory`, `POST /session/end`. It binds localhost only and
has no authentication. Without a key, `serve` still starts: `/health` reports `"llm": "no_key"` and `/chat` returns 503.

```
curl -s localhost:8787/health
curl -s localhost:8787/chat -d '{"session_id":"me","message":"what is a flush draw?"}'
```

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
env -u ANTHROPIC_API_KEY PSA_LLM=mock .venv/bin/pytest -q
PSA_LLM=mock .venv/bin/python scripts/smoke_test.py            # starts serve, checks /health and /chat, stops it, checks the port
```

The offline eval is `.venv/bin/python -m poker_assistant eval --mode mocked` (no key). A live eval spends API credits and
needs `--approve-live`.

No command leaves a process running in the background. Full local guide with troubleshooting: `docs/DEPLOY_LOCAL.md`.
