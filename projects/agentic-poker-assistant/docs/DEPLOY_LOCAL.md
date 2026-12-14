# Local deployment (macOS)

Status: final (cycle 28); setup and smoke test verified from a clean copy of the project tree. Everything here runs on one Mac, nothing is deployed
anywhere (D5). Mock mode needs no API key and no network after setup.

## Prerequisites

- macOS with `python3` 3.11 or newer (verified with 3.13) and `git`.
- A C compiler (Xcode command line tools, `xcode-select --install`) for the optional native equity helper.
- `npm` (Node) for the pinned Memory MCP server. Optional: without it, setup prints a notice and memory uses the local
  JSONL file.
- Network access during setup only (pip and npm downloads).

## Setup

```
cd projects/agentic-poker-assistant
scripts/setup.sh
```

The script creates the project-local `.venv`, installs the pinned `requirements.txt`, adds a `.pth` file so
`python -m poker_assistant` works from any directory, builds the C helper, regenerates the statistics tables and runs
their 10 validation checks, and runs `npm install --prefix mcp`. It is safe to re-run. It never reads or prints the key.
Typical duration on a clean copy: about 40 seconds.

## Start (one command)

```
.venv/bin/python -m poker_assistant serve      # HTTP API on 127.0.0.1:8787, foreground
.venv/bin/python -m poker_assistant chat       # interactive CLI
.venv/bin/python -m poker_assistant ask "what are my odds with a flush draw on the flop?"
```

Add `PSA_LLM=mock` in front for a run with no key and no network. Without a key and without mock mode, `serve` still
starts: `/health` reports `"llm": "no_key"` and `/chat` returns 503.

## Where the key comes from (D4, D9)

In live mode the app reads `ANTHROPIC_API_KEY` from the process environment first, then from
the file named by `POKER_ASSISTANT_KEY_FILE` (a `KEY=VALUE` file outside the repo; `.env.example` shows the variable
name with a placeholder). There is no default key file. The key is held in memory only: never written to `os.environ`, a file, a log or a trace. The
project does not read a `.env` inside the tree; `.env` and `.venv/` are git-ignored anyway. Never set `ANTHROPIC_API_KEY` in a shell profile, Claude settings or any committed file, and do not paste it into
chat, docs or commands. The test suite and the smoke test run with the key removed from the environment.

## Configuration

Defaults live in `config/default.yaml`; an environment variable overrides the yaml. Useful variables (all optional, see
`.env.example`): `PSA_LLM` (`mock` for no key), `PSA_HOST`, `PSA_PORT`, `PSA_MEMORY_BACKEND` (`file` skips the MCP server),
`PSA_LOG_LEVEL`, `PSA_LIVE_PLAY_POLICY`.

### Switching live_play_policy (refuse or warn)

`live_play_policy` decides what happens to a question about a hand being played right now. Default is `warn`.

- `warn`: answered like any other question; the reply ends with the fixed offline-study-advisor warning.
- `refuse`: canned refusal, no model call (D1 behavior).

Switch for one run: `PSA_LIVE_PLAY_POLICY=refuse .venv/bin/python -m poker_assistant serve`. Switch permanently: edit
`live_play_policy:` in `config/default.yaml`. Any other value is rejected at startup. The eval harness always runs with
`refuse`, whatever the config or env says, so golden-set results stay comparable. Check the effective value by asking a
live-play question in mock mode and looking for the warning (warn) or the refusal (refuse).

## Smoke test

```
PSA_LLM=mock .venv/bin/python scripts/smoke_test.py          # PSA_PORT=... to use another port
```

Starts `serve` in mock mode on a temp memory/trace dir, checks `GET /health` (200) and one `POST /chat` (200, valid
reply), stops the server and verifies nothing listens on the port. Exit 0 means PASS. Expected output ends with
`server stopped (exit 0); port 8787 free` and `SMOKE PASS`.

## Tests

```
env -u ANTHROPIC_API_KEY PSA_LLM=mock .venv/bin/python -m pytest -q    # 976 tests, about 2 minutes, mocked LLM
```

The offline eval (`python -m poker_assistant eval --mode mocked`) needs no key. A live eval spends API credits and
needs `--approve-live` (D11); it is not part of local deployment.

## Memory: view and wipe

```
.venv/bin/python -m poker_assistant memory     # show what is saved
.venv/bin/python -m poker_assistant wipe       # asks for y; --yes skips the prompt
```

Memory lives in the Memory MCP server's store, with `data/memory/memory.jsonl` as the fallback file. Over HTTP:
`GET /memory`, `DELETE /memory`.

## Stop

`serve` runs in the foreground: press Ctrl-C. To check nothing is left: `lsof -nP -iTCP:8787 -sTCP:LISTEN` prints
nothing, and `pgrep -fl poker_assistant` prints nothing.

## Troubleshooting

- `port ... already in use` or the smoke test refuses to start: another process listens there. Find it with
  `lsof -nP -iTCP:8787 -sTCP:LISTEN`, stop it, or set `PSA_PORT`.
- `/health` shows `"llm": "no_key"`: provide the key as above, or use `PSA_LLM=mock`.
- `/health` shows `mcp` as anything other than `up`, or setup said npm was not found: install Node and re-run `scripts/setup.sh`, or set
  `PSA_MEMORY_BACKEND=file`.
- C helper build fails: install the Xcode command line tools and re-run setup.
- `python3` older than 3.11: install a newer Python and remove `.venv` before re-running setup.
- Tables look stale or a check fails: `.venv/bin/python scripts/generate_tables.py` regenerates and validates them.

Hosted API, limits and ops notes (iteration 2, not deployed): see the "Hosted API" section of `README.md`.
